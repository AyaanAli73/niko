"""Deterministic candidate discovery, eligibility filtering, ranking & evidence fusion."""

from __future__ import annotations

import time
from dataclasses import replace
from typing import Any

from jarvis_lite.config.schema import JarvisConfig
from jarvis_lite.vision.models import ObservationStatus, PhysicalBounds, PrivacyClassification
from jarvis_lite.vision.targeting.models import TargetCandidate, TargetRequest
from jarvis_lite.vision.targeting.multilingual_aliases import are_reviewed_aliases


def _token_overlap_ratio(query: str, label: str) -> float:
    q_tokens = set((query or "").lower().split())
    l_tokens = set((label or "").lower().split())
    if not q_tokens or not l_tokens:
        return 0.0
    return len(q_tokens & l_tokens) / float(len(q_tokens | l_tokens))


def discover_candidates(
    *,
    request: TargetRequest,
    uia_observation: Any = None,
    browser_observation: Any = None,
    ocr_observation: Any = None,
    config: JarvisConfig | None = None,
) -> list[TargetCandidate]:
    """Gather bounded read-only TargetCandidates from active UIA, DOM, and OCR snapshots."""
    max_candidates = int(config.screen.targeting.max_candidates) if config else 50
    candidates: list[TargetCandidate] = []
    now_mono = time.monotonic()

    if uia_observation is not None and getattr(uia_observation, "status", None) == ObservationStatus.OBSERVED:
        ttl = float(config.screen.uia.observation_ttl_seconds) if config else 15.0
        for el in getattr(uia_observation, "elements", ()):
            if len(candidates) >= max_candidates:
                break
            role = getattr(getattr(el, "control_type", None), "value", str(getattr(el, "control_type", "")))
            auto_id = str(getattr(el, "automation_id", "") or "")
            id_ev = getattr(el, "identity_evidence", None)
            enabled = getattr(getattr(el, "state", None), "enabled", None)
            visible = getattr(getattr(el, "state", None), "offscreen", None)
            visibility_state = (not visible) if visible is not None else True
            candidates.append(
                TargetCandidate(
                    candidate_id=f"cand-uia-{getattr(el, 'element_reference', '')}",
                    source_backend="uia",
                    source_observation_id=str(getattr(uia_observation, "observation_id", "")),
                    element_reference=str(getattr(el, "element_reference", "")),
                    session_id=str(getattr(uia_observation, "session_id", "")),
                    target_hwnd=int(getattr(uia_observation, "target_hwnd", 0) or getattr(uia_observation, "hwnd", 0)),
                    target_pid=int(getattr(uia_observation, "target_pid", 0) or getattr(uia_observation, "pid", 0)),
                    target_identity_fingerprint=str(
                        getattr(uia_observation, "target_identity_fingerprint", "")
                        or getattr(uia_observation, "identity_fingerprint", "")
                    ),
                    safe_name=str(getattr(el, "safe_name", "") or ""),
                    control_role=role,
                    automation_id=auto_id,
                    identity_evidence={
                        "automation_id": auto_id,
                        "runtime_id_hash": getattr(id_ev, "runtime_id_hash", "") if id_ev else "",
                    },
                    scope_evidence=str(
                        getattr(uia_observation, "safe_window_title", "")
                        or getattr(uia_observation, "application_id", "")
                    ),
                    supported_interactions=("uia_invoke", "physical_click"),
                    observed_bounds=getattr(el, "physical_bounds", None) or getattr(el, "bounds", None),
                    coordinate_space="physical_screen_pixels",
                    enabled_state=enabled,
                    visibility_state=visibility_state,
                    privacy_classification=getattr(el, "privacy_classification", PrivacyClassification.PUBLIC_CHROME),
                    observed_at=str(getattr(uia_observation, "observed_at", "")),
                    expires_at=str(getattr(uia_observation, "expires_at", "")),
                    expires_at_monotonic=now_mono + ttl,
                )
            )

    if browser_observation is not None and getattr(browser_observation, "status", None) == ObservationStatus.OBSERVED:
        ttl = float(config.screen.browser.observation_ttl_seconds) if config else 15.0
        for el in getattr(browser_observation, "elements", ()):
            if len(candidates) >= max_candidates:
                break
            role = getattr(getattr(el, "role", None), "value", str(getattr(el, "role", "")))
            loc = getattr(el, "locator_descriptor", None)
            test_id = str(getattr(loc, "test_id", "") or "") if loc else ""
            candidates.append(
                TargetCandidate(
                    candidate_id=f"cand-dom-{getattr(el, 'element_reference', '')}",
                    source_backend="browser_dom",
                    source_observation_id=str(getattr(browser_observation, "observation_id", "")),
                    element_reference=str(getattr(el, "element_reference", "")),
                    session_id=str(getattr(browser_observation, "session_id", "")),
                    browser_page_id=str(getattr(browser_observation, "page_id", "")),
                    document_identity=str(getattr(browser_observation, "document_identity", "")),
                    safe_name=str(getattr(el, "safe_label", "") or ""),
                    control_role=role,
                    semantic_test_id=test_id,
                    identity_evidence={
                        "weakmap_token": getattr(el, "weakmap_token", ""),
                        "test_id": test_id,
                    },
                    scope_evidence=str(getattr(browser_observation, "page_title", "") or getattr(browser_observation, "sanitized_url", "")),
                    supported_interactions=("browser_click",),
                    observed_bounds=getattr(el, "viewport_bounds", None),
                    coordinate_space="viewport_css_pixels",
                    enabled_state=getattr(el, "enabled", None),
                    visibility_state=getattr(el, "visible", None),
                    privacy_classification=getattr(el, "privacy_classification", PrivacyClassification.PUBLIC_CHROME),
                    observed_at=str(getattr(browser_observation, "observed_at", "")),
                    expires_at=str(getattr(browser_observation, "expires_at", "")),
                    expires_at_monotonic=now_mono + ttl,
                )
            )

    allow_ocr = config.screen.targeting.allow_ocr_assisted_discovery if config else True
    if (
        allow_ocr
        and ocr_observation is not None
        and getattr(ocr_observation, "status", None) == ObservationStatus.OBSERVED
    ):
        ttl = float(config.screen.ocr.observation_ttl_seconds) if config else 10.0
        for word in getattr(ocr_observation, "words", ()):
            if len(candidates) >= max_candidates:
                break
            candidates.append(
                TargetCandidate(
                    candidate_id=f"cand-ocr-{getattr(word, 'word_reference', '')}",
                    source_backend="ocr",
                    source_observation_id=str(getattr(ocr_observation, "observation_id", "")),
                    element_reference=str(getattr(word, "word_reference", "")),
                    session_id=str(getattr(ocr_observation, "session_id", "")),
                    target_hwnd=int(getattr(ocr_observation, "target_hwnd", 0)),
                    target_pid=int(getattr(ocr_observation, "target_pid", 0)),
                    target_identity_fingerprint=str(getattr(ocr_observation, "target_identity_fingerprint", "")),
                    safe_name=str(getattr(word, "safe_display_text", "") or ""),
                    control_role="TEXT_REGION",
                    scope_evidence="OCR visual observation",
                    supported_interactions=(),
                    observed_bounds=getattr(word, "physical_screen_bounds", None) or getattr(word, "original_image_bounds", None),
                    coordinate_space="physical_screen_pixels"
                    if getattr(word, "screen_mapping_verified", False)
                    else "captured_image_pixels",
                    enabled_state=None,
                    visibility_state=True,
                    privacy_classification=getattr(word, "privacy_classification", PrivacyClassification.PUBLIC_CHROME),
                    observed_at=str(getattr(ocr_observation, "observed_at", "")),
                    expires_at=str(getattr(ocr_observation, "expires_at", "")),
                    expires_at_monotonic=now_mono + ttl,
                )
            )
    return candidates


def filter_and_rank_candidates(
    *,
    request: TargetRequest,
    candidates: list[TargetCandidate],
    config: JarvisConfig | None = None,
    now_monotonic: float | None = None,
) -> tuple[list[TargetCandidate], list[TargetCandidate]]:
    """Apply mandatory eligibility filters first, then deterministic tiered ranking."""
    now_ts = now_monotonic if now_monotonic is not None else time.monotonic()
    allow_ocr_exec = bool(config.screen.targeting.allow_ocr_only_execution) if config else False
    allow_fuzzy_exec = bool(config.screen.targeting.allow_fuzzy_execution) if config else False
    allow_fuzzy_sugg = bool(config.screen.targeting.allow_fuzzy_suggestions) if config else True
    allow_aliases = bool(config.screen.targeting.allow_multilingual_aliases) if config else True

    eligible: list[TargetCandidate] = []
    rejected: list[TargetCandidate] = []

    q_text = request.normalized_target_text.strip().lower()
    q_role = request.requested_role.strip().upper()
    q_ref = request.selected_element_reference.strip().upper()

    for cand in candidates:
        reasons: list[str] = []
        if cand.session_id and cand.session_id != request.session_id:
            reasons.append("cross_session_observation")
        if cand.expires_at_monotonic > 0.0 and now_ts > cand.expires_at_monotonic:
            reasons.append("expired_observation")
        if cand.privacy_classification in {
            PrivacyClassification.PROTECTED_BRANCH_OMITTED,
            PrivacyClassification.SENSITIVE_PASSWORD_OMITTED,
        }:
            reasons.append("privacy_or_credential_restricted")
        if cand.enabled_state is False:
            reasons.append("disabled_control")
        if cand.visibility_state is False:
            reasons.append("not_visible_or_offscreen")
        if cand.source_backend == "uia":
            if not isinstance(cand.observed_bounds, PhysicalBounds) or not cand.observed_bounds.is_valid():
                reasons.append("unverified_geometry")
        elif cand.source_backend == "ocr":
            if cand.coordinate_space != "physical_screen_pixels" and not request.discovery_only:
                reasons.append("unverified_ocr_screen_coordinates")

        if reasons:
            rejected.append(replace(cand, rejection_reasons=tuple(reasons), executable=False))
            continue

        # Tier & score computation (only for eligible candidates)
        c_name = cand.safe_name.strip().lower()
        c_role = cand.control_role.strip().upper()
        role_match = not q_role or (q_role == c_role)
        evidence: list[str] = []
        tier = 6
        score = 0
        can_execute = False

        if q_ref and cand.element_reference.upper() == q_ref:
            tier = 1
            score = 100
            evidence.append("exact_session_reference")
            can_execute = cand.source_backend in {"uia", "browser_dom"}
        elif q_text and cand.semantic_test_id and cand.semantic_test_id.lower() == q_text:
            tier = 1
            score = 95
            evidence.append("verified_semantic_test_id")
            can_execute = True
        elif q_text and cand.automation_id and cand.automation_id.lower() == q_text:
            tier = 1
            score = 95
            evidence.append("verified_automation_id")
            can_execute = True
        elif q_text and c_name == q_text and role_match:
            tier = 2
            score = 85 if q_role else 82
            evidence.append("exact_label_match")
            if q_role:
                evidence.append("exact_role_match")
            can_execute = cand.source_backend in {"uia", "browser_dom"}
        elif allow_aliases and q_text and are_reviewed_aliases(q_text, c_name) and role_match:
            tier = 3
            score = 75
            evidence.append("reviewed_multilingual_alias")
            can_execute = cand.source_backend in {"uia", "browser_dom"}
        elif cand.source_backend == "ocr" and q_text and (c_name == q_text or are_reviewed_aliases(q_text, c_name)):
            tier = 5
            score = 35
            evidence.append("ocr_label_candidate")
            can_execute = allow_ocr_exec
        elif allow_fuzzy_sugg and q_text and (q_text in c_name or _token_overlap_ratio(q_text, c_name) >= 0.5):
            tier = 4
            score = 50
            evidence.append("partial_or_fuzzy_match")
            can_execute = allow_fuzzy_exec and cand.source_backend in {"uia", "browser_dom"}
        else:
            continue

        if cand.enabled_state is True:
            evidence.append("enabled_state_verified")
        if cand.source_backend in {"uia", "browser_dom"} and cand.observed_bounds is not None:
            evidence.append("geometry_present")

        eligible.append(
            replace(
                cand,
                tier=tier,
                score=score,
                ranking_evidence=tuple(evidence),
                executable=can_execute and not request.discovery_only,
            )
        )

    # Sort by tier ascending (Tier 1 first), then score descending, then backend priority
    backend_order = {"uia": 0, "browser_dom": 1, "ocr": 2}
    eligible.sort(key=lambda c: (c.tier, -c.score, backend_order.get(c.source_backend, 9), c.element_reference))
    return eligible, rejected


def fuse_cross_backend_evidence(candidates: list[TargetCandidate]) -> list[TargetCandidate]:
    """Attach overlapping OCR evidence to UIA candidates in the same HWND without replacing identity."""
    ocr_cands = [c for c in candidates if c.source_backend == "ocr" and isinstance(c.observed_bounds, PhysicalBounds)]
    if not ocr_cands:
        return candidates

    fused: list[TargetCandidate] = []
    for cand in candidates:
        if cand.source_backend != "uia" or not isinstance(cand.observed_bounds, PhysicalBounds):
            fused.append(cand)
            continue
        ub = cand.observed_bounds
        supporting: list[str] = list(cand.supporting_ocr_refs)
        for oc in ocr_cands:
            if oc.target_hwnd and cand.target_hwnd and oc.target_hwnd != cand.target_hwnd:
                continue
            ob = oc.observed_bounds
            assert isinstance(ob, PhysicalBounds)
            # Check physical-pixel bounding-box intersection
            intersects = not (ob.right < ub.left or ob.left > ub.right or ob.bottom < ub.top or ob.top > ub.bottom)
            if intersects and (
                oc.safe_name.strip().lower() == cand.safe_name.strip().lower()
                or are_reviewed_aliases(oc.safe_name, cand.safe_name)
            ):
                if oc.element_reference not in supporting:
                    supporting.append(oc.element_reference)
        if supporting:
            fused.append(
                replace(
                    cand,
                    supporting_ocr_refs=tuple(supporting),
                    ranking_evidence=tuple(list(cand.ranking_evidence) + ["ocr_overlap_confirmed"]),
                )
            )
        else:
            fused.append(cand)
    return fused
