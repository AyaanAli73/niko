"""Tests for Part 8.4 semantic clicking, dry-run, and ToolRegistry contracts."""

from __future__ import annotations

from dataclasses import replace

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.tools.catalog import register_builtin_tools
from jarvis_lite.tools.contracts import ToolRiskLevel
from jarvis_lite.tools.registry import ToolRegistry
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
from jarvis_lite.vision.windows.foreground_resolver import ResolvedForegroundTarget


class _StubFg:
    def __init__(self, target: ResolvedForegroundTarget) -> None:
        self._target = target

    def resolve_active(self) -> ResolvedForegroundTarget:
        return self._target


def test_tool_registry_contains_part_8_4_tools_with_expected_risk() -> None:
    reg = ToolRegistry()
    register_builtin_tools(reg, finalize=True)
    read_only = {"vision.find_target", "vision.inspect_target", "vision.preview_action", "vision.clear_target_context"}
    mutating = {"vision.click_target", "vision.activate_target"}
    for tid in read_only:
        assert reg.contains(tid)
        assert reg.get(tid).risk_level == ToolRiskLevel.READ_ONLY
    for tid in mutating:
        assert reg.contains(tid)
        assert reg.get(tid).risk_level == ToolRiskLevel.CONTEXT_SENSITIVE
        assert reg.get(tid).confirmation_policy.always_required is True


def test_dry_run_and_uia_activate_dispatch_exactly_once() -> None:
    cfg = ConfigurationManager().load().config
    en_cfg = replace(
        cfg,
        screen=replace(
            cfg.screen,
            enabled=True,
            observation_only=False,
            execution=replace(cfg.screen.execution, enable_uia_invoke=True),
        ),
    )
    obs_svc = ScreenObserverService(config=en_cfg)
    fg = ResolvedForegroundTarget(
        found=True,
        allowed=True,
        hwnd=303,
        pid=404,
        bounds=PhysicalBounds(left=0, top=0, right=600, bottom=400),
        identity_fingerprint="fp-303",
    )
    obs_svc._interaction._foreground_resolver = _StubFg(fg)  # type: ignore[assignment]
    obs_svc.uia.store.put(
        WindowObservation(
            observation_id="obs-sem-1",
            request_id="r-1",
            session_id="s-sem",
            source_backend="uia",
            status=ObservationStatus.OBSERVED,
            target_hwnd=303,
            target_pid=404,
            target_identity_fingerprint="fp-303",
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
                        session_id="s-sem",
                        observation_id="obs-sem-1",
                        target_hwnd=303,
                        target_pid=404,
                        target_process_creation_time="t0",
                        automation_id="apply_btn",
                    ),
                ),
            ),
        )
    )
    disc = obs_svc.interaction.find_target("Apply button", session_id="s-sem")
    assert disc.selected_target is not None
    ref = disc.selected_target.target_reference

    dry = obs_svc.interaction.execute_target_action(
        session_id="s-sem",
        target_reference=ref,
        requested_action="activate",
        dry_run=True,
    )
    assert dry.verification_status == "DRY_RUN_COMPLETED"
    assert dry.click_count_submitted == 0

    auth = obs_svc.interaction.authorize_target(
        session_id="s-sem",
        target_reference=ref,
        requested_action="activate",
    )
    invocations: list[int] = []
    res = obs_svc.interaction.execute_target_action(
        session_id="s-sem",
        target_reference=ref,
        requested_action="activate",
        authorization_id=auth.authorization_id,
        uia_invoker=lambda: (invocations.append(1), {"mechanism": "uia_invoke", "submitted": True})[1],
        postcondition_checker=lambda _r: (True, "Status label updated."),
    )
    assert res.verification_status == "VERIFIED"
    assert res.click_count_submitted == 1
    assert len(invocations) == 1
