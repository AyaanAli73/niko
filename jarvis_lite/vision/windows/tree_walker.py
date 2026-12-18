"""Iterative, budget-enforced, two-stage privacy-aware UIA tree traversal."""

from __future__ import annotations

import json
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Protocol

from jarvis_lite.vision.models import (
    CanonicalControlType,
    ControlState,
    ElementIdentityEvidence,
    PrivacyClassification,
    UIElementObservation,
)
from jarvis_lite.vision.privacy_policy import classify_element_privacy, sanitize_control_name
from jarvis_lite.vision.windows.bounds_validator import validate_physical_bounds
from jarvis_lite.vision.windows.control_mapper import map_uia_control_type


class UIAElementAdapter(Protocol):
    """Minimal read-only UIA element adapter (never exposes mutation/value/text patterns)."""

    def get_runtime_id(self) -> tuple[int, ...]: ...
    def get_control_type_id(self) -> int | None: ...
    def get_is_password(self) -> bool | None: ...
    def get_automation_id(self) -> str: ...
    def get_class_name(self) -> str: ...
    def get_framework_id(self) -> str: ...
    def get_process_id(self) -> int | None: ...
    def get_name(self) -> str: ...
    def get_bounding_rectangle(self) -> Any: ...
    def get_is_enabled(self) -> bool | None: ...
    def get_is_offscreen(self) -> bool | None: ...
    def get_is_keyboard_focusable(self) -> bool | None: ...
    def get_has_keyboard_focus(self) -> bool | None: ...
    def get_first_child(self) -> "UIAElementAdapter | None": ...
    def get_next_sibling(self) -> "UIAElementAdapter | None": ...


@dataclass(frozen=True)
class TraversalBudgets:
    max_depth: int = 5
    max_elements: int = 150
    max_children_per_node: int = 30
    max_property_calls: int = 2000
    timeout_seconds: float = 5.0
    max_response_bytes: int = 65536


@dataclass(frozen=True)
class TraversalResult:
    elements: tuple[UIElementObservation, ...]
    visited_count: int
    retained_count: int
    redacted_count: int
    property_call_count: int
    max_observed_depth: int
    complete: bool
    truncation_reasons: tuple[str, ...]
    cancelled: bool = False
    timed_out: bool = False


def traverse_uia_tree(
    root: UIAElementAdapter,
    *,
    budgets: TraversalBudgets,
    session_id: str,
    observation_id: str,
    target_hwnd: int,
    target_pid: int,
    target_ctime: str,
    expires_at: str,
    cancel_event: threading.Event | None = None,
    deadline_monotonic: float | None = None,
) -> TraversalResult:
    """Traverse UIA Control View iteratively with two-stage privacy inspection and hard budgets."""
    deadline = deadline_monotonic or (time.monotonic() + float(budgets.timeout_seconds))
    elements: list[UIElementObservation] = []
    seen_runtime_ids: set[tuple[int, ...]] = set()
    trunc_reasons: list[str] = []

    visited = 0
    redacted = 0
    prop_calls = 0
    max_depth_seen = 0
    approx_bytes = 0
    ref_seq = 0
    cancelled = False
    timed_out = False

    def _add_reason(reason: str) -> None:
        if reason not in trunc_reasons:
            trunc_reasons.append(reason)

    # Stack entries: (adapter, parent_ref, depth, ancestor_restricted)
    stack: list[tuple[UIAElementAdapter, str | None, int, bool]] = [(root, None, 0, False)]

    while stack:
        if cancel_event is not None and cancel_event.is_set():
            cancelled = True
            _add_reason("Cancelled during traversal.")
            break
        if time.monotonic() >= deadline:
            timed_out = True
            _add_reason("Observation deadline reached.")
            break
        if len(elements) >= budgets.max_elements:
            _add_reason(f"Node limit reached ({budgets.max_elements}).")
            break
        if prop_calls >= budgets.max_property_calls:
            _add_reason(f"Property-call budget reached ({budgets.max_property_calls}).")
            break

        node, parent_ref, depth, anc_restricted = stack.pop(0)
        visited += 1
        max_depth_seen = max(max_depth_seen, depth)

        # Stage A: Structural & privacy classification BEFORE reading Name
        rid = node.get_runtime_id()
        prop_calls += 1
        if rid:
            if rid in seen_runtime_ids:
                continue
            seen_runtime_ids.add(rid)

        native_ct = node.get_control_type_id()
        prop_calls += 1
        ct = map_uia_control_type(native_ct)

        is_pwd = node.get_is_password()
        prop_calls += 1
        aid = node.get_automation_id()
        prop_calls += 1
        cls_name = node.get_class_name()
        prop_calls += 1

        privacy = classify_element_privacy(
            control_type=ct,
            is_password=is_pwd,
            automation_id=aid,
            class_name=cls_name,
            ancestor_restricted=anc_restricted,
        )

        ref_seq += 1
        ref_id = f"E{ref_seq:03d}"
        now_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")

        if privacy in {PrivacyClassification.SENSITIVE_PASSWORD_OMITTED, PrivacyClassification.PROTECTED_BRANCH_OMITTED}:
            redacted += 1
            _add_reason("Sensitive or password branch omitted.")
            obs_el = UIElementObservation(
                element_reference=ref_id,
                parent_reference=parent_ref,
                control_type=ct,
                native_control_type_id=native_ct,
                safe_name=sanitize_control_name("", privacy=privacy, control_type=ct),
                automation_id="",
                framework_id="",
                class_name=cls_name,
                physical_bounds=None,
                state=ControlState(bounds_valid=False, visibility_assessment="redacted", state_observed_at=now_iso),
                privacy_classification=privacy,
                reference_eligible=False,
                depth=depth,
                observed_at=now_iso,
            )
            elements.append(obs_el)
            # Do NOT traverse children of sensitive/password branches
            continue

        # Stage B: Approved metadata inspection (never ValuePattern or TextPattern)
        raw_name = "" if privacy == PrivacyClassification.RESTRICTED_TEXT_REDACTED else node.get_name()
        if privacy != PrivacyClassification.RESTRICTED_TEXT_REDACTED:
            prop_calls += 1
        else:
            redacted += 1

        fw_id = node.get_framework_id()
        prop_calls += 1
        prov_pid = node.get_process_id()
        prop_calls += 1
        bounds = validate_physical_bounds(node.get_bounding_rectangle())
        prop_calls += 1
        enabled = node.get_is_enabled()
        offscreen = node.get_is_offscreen()
        focusable = node.get_is_keyboard_focusable()
        focused = node.get_has_keyboard_focus()
        prop_calls += 4

        vis_assess = "offscreen" if offscreen is True else ("onscreen_unverified_occlusion" if bounds is not None else "no_valid_bounds")
        safe_name = sanitize_control_name(raw_name, privacy=privacy, control_type=ct)

        obs_el = UIElementObservation(
            element_reference=ref_id,
            parent_reference=parent_ref,
            control_type=ct,
            native_control_type_id=native_ct,
            safe_name=safe_name,
            automation_id=aid,
            framework_id=fw_id,
            class_name=cls_name,
            physical_bounds=bounds,
            state=ControlState(
                enabled=enabled,
                offscreen=offscreen,
                keyboard_focusable=focusable,
                has_keyboard_focus=focused,
                bounds_valid=bounds is not None,
                visibility_assessment=vis_assess,
                state_observed_at=now_iso,
            ),
            privacy_classification=privacy,
            reference_eligible=(privacy == PrivacyClassification.PUBLIC_CHROME or ct == CanonicalControlType.EDIT),
            depth=depth,
            observed_at=now_iso,
            identity_evidence=ElementIdentityEvidence(
                session_id=session_id,
                observation_id=observation_id,
                target_hwnd=target_hwnd,
                target_pid=target_pid,
                target_process_creation_time=target_ctime,
                opaque_runtime_id=rid,
                automation_id=aid,
                control_type=ct.value,
                provider_pid=prov_pid,
                observed_at=now_iso,
                expires_at=expires_at,
            ),
        )

        el_bytes = len(json.dumps(obs_el.to_safe_dict(), ensure_ascii=False).encode("utf-8"))
        if approx_bytes + el_bytes > budgets.max_response_bytes:
            _add_reason(f"Response size limit reached ({budgets.max_response_bytes} bytes).")
            break
        approx_bytes += el_bytes
        elements.append(obs_el)

        if depth >= budgets.max_depth:
            _add_reason(f"Maximum depth reached ({budgets.max_depth}).")
            continue

        # Enqueue bounded children
        child = node.get_first_child()
        child_cnt = 0
        while child is not None:
            if child_cnt >= budgets.max_children_per_node:
                _add_reason(f"Children-per-node limit reached ({budgets.max_children_per_node}).")
                break
            stack.append((child, ref_id, depth + 1, False))
            child_cnt += 1
            child = child.get_next_sibling()

    complete = not trunc_reasons and not cancelled and not timed_out
    return TraversalResult(
        elements=tuple(elements),
        visited_count=visited,
        retained_count=len(elements),
        redacted_count=redacted,
        property_call_count=prop_calls,
        max_observed_depth=max_depth_seen,
        complete=complete,
        truncation_reasons=tuple(trunc_reasons),
        cancelled=cancelled,
        timed_out=timed_out,
    )
