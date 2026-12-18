"""Tests for Part 8.4 cancellation before and during preflight."""

from __future__ import annotations

import threading
from dataclasses import replace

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


def test_cancel_event_prevents_discovery_and_execution() -> None:
    cfg = ConfigurationManager().load().config
    en_cfg = replace(
        cfg,
        screen=replace(
            cfg.screen,
            enabled=True,
            observation_only=False,
            execution=replace(cfg.screen.execution, enable_semantic_clicking=True),
        ),
    )
    obs_svc = ScreenObserverService(config=en_cfg)
    obs_svc.uia.store.put(
        WindowObservation(
            observation_id="obs-can-1",
            request_id="r-1",
            session_id="s-can",
            source_backend="uia",
            status=ObservationStatus.OBSERVED,
            target_hwnd=101,
            target_pid=202,
            target_identity_fingerprint="fp-101",
            expires_at="2099-01-01T00:00:00+00:00",
            elements=(
                UIElementObservation(
                    element_reference="E001",
                    parent_reference=None,
                    control_type=CanonicalControlType.BUTTON,
                    native_control_type_id=50000,
                    safe_name="Apply",
                    automation_id="apply_btn",
                    framework_id="Win32",
                    class_name="Button",
                    physical_bounds=PhysicalBounds(left=10, top=10, right=60, bottom=40),
                    state=ControlState(enabled=True, offscreen=False),
                    privacy_classification=PrivacyClassification.PUBLIC_CHROME,
                    reference_eligible=True,
                    depth=1,
                    observed_at="2026-12-17T00:00:00+00:00",
                    identity_evidence=ElementIdentityEvidence(
                        session_id="s-can",
                        observation_id="obs-can-1",
                        target_hwnd=101,
                        target_pid=202,
                        target_process_creation_time="t0",
                        automation_id="apply_btn",
                    ),
                ),
            ),
        )
    )

    cancel = threading.Event()
    cancel.set()

    disc = obs_svc.interaction.find_target("Apply button", session_id="s-can", cancel_event=cancel)
    assert disc.error_code == "CANCELLED"

    # Now find cleanly, authorize, then cancel before execute -> zero clicks submitted
    disc_ok = obs_svc.interaction.find_target("Apply button", session_id="s-can")
    assert disc_ok.selected_target is not None
    ref = disc_ok.selected_target.target_reference
    auth = obs_svc.interaction.authorize_target(session_id="s-can", target_reference=ref)

    clicks: list[int] = []
    res = obs_svc.interaction.execute_target_action(
        session_id="s-can",
        target_reference=ref,
        requested_action="click",
        authorization_id=auth.authorization_id,
        cancel_event=cancel,
        mouse_clicker=lambda *, x, y, hwnd: (clicks.append(1), {"submitted": True})[1],
    )
    assert res.error_code == "CANCELLED"
    assert res.click_count_submitted == 0
    assert len(clicks) == 0
