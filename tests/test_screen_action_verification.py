"""Tests for Part 8.4 post-action verification honesty and zero mutation retries."""

from __future__ import annotations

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
from jarvis_lite.vision.targeting.errors import ScreenTargetingError
from jarvis_lite.vision.windows.foreground_resolver import ResolvedForegroundTarget


class _StubFg:
    def __init__(self, target: ResolvedForegroundTarget) -> None:
        self._target = target

    def resolve_active(self) -> ResolvedForegroundTarget:
        return self._target


def test_unverified_postcondition_and_no_retry_on_timeout() -> None:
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
    fg = ResolvedForegroundTarget(
        found=True,
        allowed=True,
        hwnd=808,
        pid=909,
        bounds=PhysicalBounds(left=0, top=0, right=600, bottom=400),
        identity_fingerprint="fp-808",
    )
    obs_svc._interaction._foreground_resolver = _StubFg(fg)  # type: ignore[assignment]
    obs_svc.uia.store.put(
        WindowObservation(
            observation_id="obs-ver-1",
            request_id="r-1",
            session_id="s-ver",
            source_backend="uia",
            status=ObservationStatus.OBSERVED,
            target_hwnd=808,
            target_pid=909,
            target_identity_fingerprint="fp-808",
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
                    physical_bounds=PhysicalBounds(left=50, top=50, right=120, bottom=80),
                    state=ControlState(enabled=True, offscreen=False),
                    privacy_classification=PrivacyClassification.PUBLIC_CHROME,
                    reference_eligible=True,
                    depth=1,
                    observed_at="2026-12-17T00:00:00+00:00",
                    identity_evidence=ElementIdentityEvidence(
                        session_id="s-ver",
                        observation_id="obs-ver-1",
                        target_hwnd=808,
                        target_pid=909,
                        target_process_creation_time="t0",
                        automation_id="apply_btn",
                    ),
                ),
            ),
        )
    )
    disc = obs_svc.interaction.find_target("Apply button", session_id="s-ver")
    assert disc.selected_target is not None
    ref = disc.selected_target.target_reference

    # Case 1: Submitted, but postcondition returns False -> UNVERIFIED (not VERIFIED)
    auth1 = obs_svc.interaction.authorize_target(
        session_id="s-ver",
        target_reference=ref,
        requested_action="click",
    )
    res_unver = obs_svc.interaction.execute_target_action(
        session_id="s-ver",
        target_reference=ref,
        requested_action="click",
        authorization_id=auth1.authorization_id,
        mouse_clicker=lambda *, x, y, hwnd: {"mechanism": "physical_click", "submitted": True},
        postcondition_checker=lambda _r: (False, "Status label did not change."),
    )
    assert res_unver.input_submission_status == "SUBMITTED"
    assert res_unver.verification_status == "UNVERIFIED"

    # Case 2: Timeout on dispatch -> side_effect_possible=True and zero automatic retries
    auth2 = obs_svc.interaction.authorize_target(
        session_id="s-ver",
        target_reference=ref,
        requested_action="click",
    )
    attempts: list[int] = []

    def _timeout_click(*, x: int, y: int, hwnd: int) -> dict[str, object]:
        attempts.append(1)
        raise ScreenTargetingError("TIMEOUT", "Native dispatch timed out.")

    res_to = obs_svc.interaction.execute_target_action(
        session_id="s-ver",
        target_reference=ref,
        requested_action="click",
        authorization_id=auth2.authorization_id,
        mouse_clicker=_timeout_click,
    )
    assert len(attempts) == 1
    assert res_to.error_code == "TIMEOUT"
    assert res_to.side_effect_possible is True
