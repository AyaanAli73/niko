"""Tests for Part 8.1 session-bound element references, expiry, and window-move invalidation."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from jarvis_lite.vision.models import (
    CanonicalControlType,
    ControlState,
    ObservationStatus,
    PhysicalBounds,
    PrivacyClassification,
    UIElementObservation,
    WindowObservation,
)
from jarvis_lite.vision.reference_registry import ElementReferenceRegistry


def _obs(session_id: str, expires_at: str, bounds=(100, 100, 500, 400)) -> WindowObservation:
    el = UIElementObservation(
        element_reference="E001",
        parent_reference=None,
        control_type=CanonicalControlType.BUTTON,
        native_control_type_id=50000,
        safe_name="Save Draft",
        automation_id="btn_save",
        framework_id="Tk",
        class_name="Button",
        physical_bounds=PhysicalBounds(120, 120, 200, 150),
        state=ControlState(enabled=True, offscreen=False, bounds_valid=True),
        privacy_classification=PrivacyClassification.PUBLIC_CHROME,
        reference_eligible=True,
        depth=1,
        observed_at="2026-12-16T00:00:00+00:00",
    )
    return WindowObservation(
        observation_id="obs_1",
        request_id="req_1",
        session_id=session_id,
        source_backend="uia",
        status=ObservationStatus.OBSERVED,
        target_hwnd=1010,
        target_pid=2020,
        window_bounds=PhysicalBounds(*bounds),
        expires_at=expires_at,
        elements=(el,),
    )


def test_cross_session_expiry_and_window_move_invalidation() -> None:
    reg = ElementReferenceRegistry()
    future = (datetime.now(timezone.utc) + timedelta(seconds=30)).isoformat(timespec="seconds")
    reg.register_observation(_obs("sess_a", future))

    # Cross-session rejected
    ok_b, st_b, _, _ = reg.resolve(session_id="sess_b", element_reference="E001")
    assert ok_b is False and st_b == ObservationStatus.ELEMENT_NOT_AVAILABLE

    # Valid same session + matching HWND/PID/bounds
    ok_a, st_a, el_a, _ = reg.resolve(
        session_id="sess_a",
        element_reference="E001",
        current_foreground_hwnd=1010,
        current_foreground_pid=2020,
        current_foreground_bounds=(100, 100, 500, 400),
    )
    assert ok_a is True and st_a == ObservationStatus.OBSERVED and el_a is not None

    # Window moved -> TARGET_CHANGED
    ok_mv, st_mv, _, _ = reg.resolve(
        session_id="sess_a",
        element_reference="E001",
        current_foreground_hwnd=1010,
        current_foreground_pid=2020,
        current_foreground_bounds=(300, 300, 700, 600),
    )
    assert ok_mv is False and st_mv == ObservationStatus.TARGET_CHANGED

    # Expired -> REFERENCE_EXPIRED
    past = (datetime.now(timezone.utc) - timedelta(seconds=5)).isoformat(timespec="seconds")
    reg.register_observation(_obs("sess_exp", past))
    ok_exp, st_exp, _, _ = reg.resolve(session_id="sess_exp", element_reference="E001")
    assert ok_exp is False and st_exp == ObservationStatus.REFERENCE_EXPIRED
