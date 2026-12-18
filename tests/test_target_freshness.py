"""Tests for Part 8.4 target-reference TTL expiry, cross-session isolation, & replacement."""

from __future__ import annotations

import pytest

from jarvis_lite.vision.models import PhysicalBounds
from jarvis_lite.vision.targeting.errors import ScreenTargetingError
from jarvis_lite.vision.targeting.models import TargetCandidate, TargetRiskTier
from jarvis_lite.vision.targeting.target_registry import TargetReferenceRegistry


def test_target_reference_ttl_and_cross_session_rejection() -> None:
    now = [100.0]
    reg = TargetReferenceRegistry(ttl_seconds=15.0, clock=lambda: now[0])
    cand = TargetCandidate(
        candidate_id="cand-1",
        source_backend="uia",
        source_observation_id="obs-1",
        element_reference="E001",
        session_id="s1",
        target_hwnd=101,
        target_pid=202,
        target_identity_fingerprint="fp-1",
        safe_name="Apply",
        control_role="BUTTON",
        observed_bounds=PhysicalBounds(left=10, top=10, right=60, bottom=40),
        expires_at_monotonic=108.0,  # Shorter source TTL capped cleanly
    )
    rec = reg.register_selection(
        session_id="s1",
        candidate=cand,
        requested_action="click",
        risk_tier=TargetRiskTier.LOW_HARMLESS_UI,
    )
    assert rec.target_reference == "T001"

    # Valid inside source TTL
    assert reg.get_record(session_id="s1", target_reference="T001").target_reference == "T001"

    # Cross-session rejected
    with pytest.raises(ScreenTargetingError) as exc_cross:
        reg.get_record(session_id="s2", target_reference="T001")
    assert exc_cross.value.code == "PERMISSION_DENIED"

    # Expired after source TTL (108.0s), even though 15s hasn't elapsed yet
    now[0] = 109.0
    with pytest.raises(ScreenTargetingError) as exc_exp:
        reg.get_record(session_id="s1", target_reference="T001")
    assert exc_exp.value.code == "REFERENCE_EXPIRED"
