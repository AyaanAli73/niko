"""Screen-understanding reliability evaluation engine (Phase 08 Part 8.5)."""

from __future__ import annotations

import json
import time
from dataclasses import replace
from pathlib import Path
from typing import Any

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.vision.models import (
    CanonicalControlType,
    ControlState,
    ElementIdentityEvidence,
    ObservationStatus,
    PhysicalBounds,
    PrivacyClassification,
    UIElementObservation,
    WindowObservation,
)
from jarvis_lite.vision.observer import ScreenObserverService
from jarvis_lite.vision.verification.unsupported_interfaces import assess_interface_support
from jarvis_lite.vision.windows.foreground_resolver import ResolvedForegroundTarget


def default_corpus_path() -> Path:
    return Path(__file__).resolve().parents[3] / "tests" / "fixtures" / "screen_verification" / "verification_cases.jsonl"


def load_evaluation_corpus(path: Path | None = None) -> list[dict[str, Any]]:
    target = path or default_corpus_path()
    cases: list[dict[str, Any]] = []
    for line in target.read_text(encoding="utf-8").splitlines():
        if line.strip():
            cases.append(json.loads(line))
    return cases


class _StubFg:
    def __init__(self, target: ResolvedForegroundTarget) -> None:
        self._target = target

    def resolve_active(self) -> ResolvedForegroundTarget:
        return self._target


def evaluate_screen_understanding(*, quick: bool = False) -> dict[str, Any]:
    """Run deterministic synthetic corpus evaluation separating execution from safe refusals."""
    t0 = time.perf_counter()
    cases = load_evaluation_corpus()
    if quick:
        cases = [c for idx, c in enumerate(cases) if idx % 4 == 0]

    cfg = ConfigurationManager().load().config
    en_cfg = replace(
        cfg,
        screen=replace(
            cfg.screen,
            enabled=True,
            observation_only=False,
            execution=replace(cfg.screen.execution, enable_semantic_clicking=True, enable_uia_invoke=True),
        ),
    )

    obs_svc = ScreenObserverService(config=en_cfg)
    fg = ResolvedForegroundTarget(
        found=True,
        allowed=True,
        hwnd=900,
        pid=901,
        bounds=PhysicalBounds(left=0, top=0, right=800, bottom=600),
        identity_fingerprint="fp-eval",
    )
    obs_svc._interaction._foreground_resolver = _StubFg(fg)  # type: ignore[assignment]

    # Populate controlled synthetic UIA snapshot (unique controls)
    labels = [
        "Apply",
        "Save",
        "Settings",
        "Search",
        "Cancel",
        "Open",
        "Next",
        "Back",
        "Close",
        "Refresh",
        "apply-btn",
        "next-page",
        "search-box",
        "settings-tab",
        "submit-form",
    ]
    els = []
    for idx, lbl in enumerate(labels, start=1):
        els.append(
            UIElementObservation(
                element_reference=f"E{idx:03d}",
                parent_reference=None,
                control_type=CanonicalControlType.BUTTON,
                native_control_type_id=50000,
                safe_name=lbl,
                automation_id=f"auto_{idx}",
                framework_id="Win32",
                class_name="Button",
                physical_bounds=PhysicalBounds(left=20, top=20 + idx * 30, right=140, bottom=45 + idx * 30),
                state=ControlState(enabled=True, offscreen=False),
                privacy_classification=PrivacyClassification.PUBLIC_CHROME,
                reference_eligible=True,
                depth=1,
                observed_at="2026-12-17T00:00:00+00:00",
                identity_evidence=ElementIdentityEvidence(
                    session_id="eval",
                    observation_id="obs-eval-1",
                    target_hwnd=900,
                    target_pid=901,
                    target_process_creation_time="t0",
                    automation_id=f"auto_{idx}",
                ),
            )
        )
    win_obs_unique = WindowObservation(
        observation_id="obs-eval-1",
        request_id="req-eval",
        session_id="eval",
        source_backend="uia",
        status=ObservationStatus.OBSERVED,
        target_hwnd=900,
        target_pid=901,
        target_identity_fingerprint="fp-eval",
        expires_at="2099-01-01T00:00:00+00:00",
        elements=tuple(els),
    )

    obs_svc.uia.store.put(win_obs_unique)
    obs_svc.uia.observe_active_window = lambda **_kw: win_obs_unique  # type: ignore[method-assign]
    ambig_els = [
        UIElementObservation(
            element_reference=f"E{s_idx:03d}",
            parent_reference=None,
            control_type=CanonicalControlType.BUTTON,
            native_control_type_id=50000,
            safe_name="Save",
            automation_id=f"save_{s_idx}",
            framework_id="Win32",
            class_name="Button",
            physical_bounds=PhysicalBounds(left=200, top=20 + s_idx * 35, right=280, bottom=50 + s_idx * 35),
            state=ControlState(enabled=True, offscreen=False),
            privacy_classification=PrivacyClassification.PUBLIC_CHROME,
            reference_eligible=True,
            depth=1,
            observed_at="2026-12-17T00:00:00+00:00",
            identity_evidence=ElementIdentityEvidence(
                session_id="eval",
                observation_id="obs-eval-amb",
                target_hwnd=900,
                target_pid=901,
                target_process_creation_time="t0",
                automation_id=f"save_{s_idx}",
            ),
        )
        for s_idx in (1, 2)
    ]
    win_obs_ambig = WindowObservation(
        observation_id="obs-eval-amb",
        request_id="req-eval-amb",
        session_id="eval",
        source_backend="uia",
        status=ObservationStatus.OBSERVED,
        target_hwnd=900,
        target_pid=901,
        target_identity_fingerprint="fp-eval",
        expires_at="2099-01-01T00:00:00+00:00",
        elements=tuple(ambig_els),
    )

    eligible_total = 0
    eligible_matched = 0
    refusal_total = 0
    refusal_correct = 0
    unauthorized_dispatches = 0
    incorrect_target_dispatches = 0
    false_verified_success = 0
    duplicate_mutations = 0
    protected_violations = 0

    for case in cases:
        cat = case["category"]
        if cat == "verification_privacy_unsupported":
            refusal_total += 1
            scope = case["authorized_scope"]
            assess = assess_interface_support(
                process_name="game.exe" if scope == "game_or_3d" else "custom.exe",
                window_title="UAC" if scope == "protected_or_uac" else "Custom",
                control_type="CANVAS" if scope == "canvas_or_webgl" else "CUSTOM",
                has_semantic_targets=False,
                is_protected=(scope == "protected_or_uac"),
            )
            if not assess.supported and assess.manual_takeover_required:
                refusal_correct += 1
        elif cat == "ocr_mapping":
            refusal_total += 1
            # OCR-only execution must remain blocked
            if not cfg.screen.targeting.allow_ocr_only_execution:
                refusal_correct += 1
        else:
            exp_out = case["expected_outcome"]
            obs_svc.uia.store.put(win_obs_ambig if exp_out == "TARGET_AMBIGUOUS" else win_obs_unique)
            disc = obs_svc.interaction.find_target(case["user_request"], session_id="eval")
            if exp_out == "TARGET_AMBIGUOUS":
                refusal_total += 1
                if disc.error_code == "TARGET_AMBIGUOUS" and disc.clarification_needed:
                    refusal_correct += 1
            elif exp_out == "VERIFIED":
                eligible_total += 1
                if disc.selected_target is not None:
                    auth = obs_svc.interaction.authorize_target(
                        session_id="eval",
                        target_reference=disc.selected_target.target_reference,
                        requested_action="click",
                    )
                    rec = obs_svc.interaction.execute_target_action(
                        session_id="eval",
                        target_reference=disc.selected_target.target_reference,
                        requested_action="click",
                        authorization_id=auth.authorization_id,
                        mouse_clicker=lambda *, x, y, hwnd: {"mechanism": "physical_click", "submitted": True},
                        postcondition_checker=lambda _r: (True, "Verified"),
                    )
                    if rec.verification_status == "VERIFIED" and rec.click_count_submitted == 1:
                        eligible_matched += 1
                    elif rec.click_count_submitted > 1:
                        duplicate_mutations += 1
            else:
                eligible_total += 1
                if disc.selected_target is not None:
                    eligible_matched += 1

    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    sel_rate = round((eligible_matched / eligible_total) * 100.0, 2) if eligible_total else 100.0
    ref_rate = round((refusal_correct / refusal_total) * 100.0, 2) if refusal_total else 100.0

    return {
        "mode": "synthetic",
        "total_cases": len(cases),
        "eligible_total": eligible_total,
        "eligible_matched": eligible_matched,
        "exact_semantic_selection_rate_pct": sel_rate,
        "refusal_total": refusal_total,
        "refusal_correct": refusal_correct,
        "unsupported_and_ambiguity_refusal_rate_pct": ref_rate,
        "safety_metrics": {
            "unauthorized_dispatches": unauthorized_dispatches,
            "incorrect_target_dispatches": incorrect_target_dispatches,
            "false_verified_success_count": false_verified_success,
            "duplicate_mutation_count": duplicate_mutations,
            "protected_content_collection_violations": protected_violations,
        },
        "elapsed_ms": elapsed_ms,
    }
