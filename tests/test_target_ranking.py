"""Tests for Part 8.4 deterministic candidate ranking, eligibility filtering, & OCR fusion."""

from __future__ import annotations

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.vision.models import PhysicalBounds, PrivacyClassification
from jarvis_lite.vision.targeting.candidate_ranker import (
    filter_and_rank_candidates,
    fuse_cross_backend_evidence,
)
from jarvis_lite.vision.targeting.models import TargetCandidate
from jarvis_lite.vision.targeting.multilingual_aliases import parse_target_request


def test_semantic_ranks_before_ocr_and_disabled_rejected() -> None:
    cfg = ConfigurationManager().load().config
    req = parse_target_request("Save button par click karo", session_id="s1")

    cands = [
        TargetCandidate(
            candidate_id="ocr-1",
            source_backend="ocr",
            source_observation_id="ocr-obs",
            element_reference="O001",
            session_id="s1",
            target_hwnd=101,
            safe_name="Save",
            control_role="TEXT_REGION",
            observed_bounds=PhysicalBounds(left=20, top=20, right=70, bottom=45),
            coordinate_space="physical_screen_pixels",
            enabled_state=None,
            visibility_state=True,
        ),
        TargetCandidate(
            candidate_id="uia-disabled",
            source_backend="uia",
            source_observation_id="uia-obs",
            element_reference="E002",
            session_id="s1",
            target_hwnd=101,
            safe_name="Save",
            control_role="BUTTON",
            automation_id="save_btn_disabled",
            observed_bounds=PhysicalBounds(left=100, top=20, right=160, bottom=45),
            enabled_state=False,
            visibility_state=True,
        ),
        TargetCandidate(
            candidate_id="uia-enabled",
            source_backend="uia",
            source_observation_id="uia-obs",
            element_reference="E001",
            session_id="s1",
            target_hwnd=101,
            safe_name="Save",
            control_role="BUTTON",
            automation_id="save_btn",
            observed_bounds=PhysicalBounds(left=15, top=15, right=75, bottom=50),
            enabled_state=True,
            visibility_state=True,
        ),
        TargetCandidate(
            candidate_id="uia-protected",
            source_backend="uia",
            source_observation_id="uia-obs",
            element_reference="E003",
            session_id="s1",
            target_hwnd=101,
            safe_name="Save",
            control_role="BUTTON",
            observed_bounds=PhysicalBounds(left=200, top=20, right=260, bottom=50),
            enabled_state=True,
            visibility_state=True,
            privacy_classification=PrivacyClassification.SENSITIVE_PASSWORD_OMITTED,
        ),
    ]

    eligible, rejected = filter_and_rank_candidates(request=req, candidates=cands, config=cfg)
    assert len(rejected) == 2
    assert any("disabled_control" in r.rejection_reasons for r in rejected)
    assert any("privacy_or_credential_restricted" in r.rejection_reasons for r in rejected)

    assert eligible[0].element_reference == "E001"
    assert eligible[0].tier < eligible[1].tier
    assert eligible[1].element_reference == "O001"
    assert eligible[1].executable is False  # OCR-only execution disabled

    fused = fuse_cross_backend_evidence(eligible)
    assert "O001" in fused[0].supporting_ocr_refs
