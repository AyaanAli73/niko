"""Tests for Part 8.4 duplicate target ambiguity & snapshot-locked clarification."""

from __future__ import annotations

import pytest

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
from jarvis_lite.vision.targeting.errors import ScreenTargetingError
from jarvis_lite.vision.targeting.models import ActionLifecycleState


def test_duplicate_save_buttons_require_clarification_and_snapshot_resolves() -> None:
    cfg = ConfigurationManager().load().config
    obs_svc = ScreenObserverService(config=cfg)
    obs = WindowObservation(
        observation_id="obs-amb-1",
        request_id="req-1",
        session_id="s-amb",
        source_backend="uia",
        status=ObservationStatus.OBSERVED,
        target_hwnd=777,
        target_pid=888,
        application_id="native_fixture.py",
        safe_window_title="Fixture",
        target_identity_fingerprint="fp-777",
        expires_at="2099-01-01T00:00:00+00:00",
        elements=(
            UIElementObservation(
                element_reference="E001",
                parent_reference=None,
                control_type=CanonicalControlType.BUTTON,
                native_control_type_id=50000,
                safe_name="Save",
                automation_id="save_toolbar",
                framework_id="Win32",
                class_name="Button",
                physical_bounds=PhysicalBounds(left=10, top=10, right=60, bottom=40),
                state=ControlState(enabled=True, offscreen=False),
                privacy_classification=PrivacyClassification.PUBLIC_CHROME,
                reference_eligible=True,
                depth=1,
                observed_at="2026-12-17T00:00:00+00:00",
                identity_evidence=ElementIdentityEvidence(
                    session_id="s-amb",
                    observation_id="obs-amb-1",
                    target_hwnd=777,
                    target_pid=888,
                    target_process_creation_time="t0",
                    automation_id="save_toolbar",
                ),
            ),
            UIElementObservation(
                element_reference="E002",
                parent_reference=None,
                control_type=CanonicalControlType.BUTTON,
                native_control_type_id=50000,
                safe_name="Save",
                automation_id="save_dialog",
                framework_id="Win32",
                class_name="Button",
                physical_bounds=PhysicalBounds(left=10, top=80, right=60, bottom=110),
                state=ControlState(enabled=True, offscreen=False),
                privacy_classification=PrivacyClassification.PUBLIC_CHROME,
                reference_eligible=True,
                depth=1,
                observed_at="2026-12-17T00:00:00+00:00",
                identity_evidence=ElementIdentityEvidence(
                    session_id="s-amb",
                    observation_id="obs-amb-1",
                    target_hwnd=777,
                    target_pid=888,
                    target_process_creation_time="t0",
                    automation_id="save_dialog",
                ),
            ),
        ),
    )
    obs_svc.uia.store.put(obs)

    res = obs_svc.interaction.find_target("Save button par click karo", session_id="s-amb")
    assert res.lifecycle_state == ActionLifecycleState.CLARIFICATION_REQUIRED
    assert res.clarification_needed is True
    assert res.selected_target is None
    assert res.error_code == "TARGET_AMBIGUOUS"

    # Resolve using Hindi ordinal "pehla wala"
    chosen = obs_svc.interaction.resolve_clarification(
        session_id="s-amb",
        snapshot_id=res.clarification_snapshot_id,
        choice_text="pehla wala",
    )
    assert chosen.original_element_reference == "E001"

    # Cross-session clarification resolution rejected
    with pytest.raises(ScreenTargetingError) as exc_info:
        obs_svc.interaction.resolve_clarification(
            session_id="other-session",
            snapshot_id=res.clarification_snapshot_id,
            choice_text="1",
        )
    assert exc_info.value.code == "PERMISSION_DENIED"
