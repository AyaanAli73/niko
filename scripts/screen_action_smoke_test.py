"""Controlled screen-action & window-movement smoke test (Part 8.4)."""

from __future__ import annotations

import argparse
import json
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
from jarvis_lite.vision.windows.foreground_resolver import ResolvedForegroundTarget


class _MovingResolver:
    def __init__(self, target: ResolvedForegroundTarget) -> None:
        self.target = target

    def resolve_active(self) -> ResolvedForegroundTarget:
        return self.target


def run_synthetic_action_smoke(*, move_before_click: bool = True) -> dict[str, object]:
    cfg = ConfigurationManager().load().config
    # Enable reviewed semantic clicking in memory for controlled synthetic smoke test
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
    fg_target = ResolvedForegroundTarget(
        found=True,
        allowed=True,
        hwnd=505,
        pid=606,
        process_name="native_fixture.py",
        title="JARVIS Part 8.4 Native Fixture",
        window_state="NORMAL",
        bounds=PhysicalBounds(left=100, top=100, right=560, bottom=420),
        identity_fingerprint="fp-505",
    )
    resolver = _MovingResolver(fg_target)
    obs_svc._interaction._foreground_resolver = resolver  # type: ignore[assignment]

    obs1 = WindowObservation(
        observation_id="obs-act-1",
        request_id="req-1",
        session_id="act-smoke",
        source_backend="uia",
        status=ObservationStatus.OBSERVED,
        target_hwnd=505,
        target_pid=606,
        application_id="native_fixture.py",
        safe_window_title="JARVIS Part 8.4 Native Fixture",
        target_identity_fingerprint="fp-505",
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
                physical_bounds=PhysicalBounds(left=140, top=150, right=220, bottom=185),
                state=ControlState(enabled=True, offscreen=False),
                privacy_classification=PrivacyClassification.PUBLIC_CHROME,
                reference_eligible=True,
                depth=1,
                observed_at="2026-12-17T00:00:00+00:00",
                identity_evidence=ElementIdentityEvidence(
                    session_id="act-smoke",
                    observation_id="obs-act-1",
                    target_hwnd=505,
                    target_pid=606,
                    target_process_creation_time="t0",
                    automation_id="apply_btn",
                ),
            ),
        ),
    )
    obs_svc.uia.store.put(obs1)
    disc = obs_svc.interaction.find_target("Apply button par click karo", session_id="act-smoke")
    assert disc.selected_target is not None
    ref = disc.selected_target.target_reference
    auth = obs_svc.interaction.authorize_target(session_id="act-smoke", target_reference=ref)

    if move_before_click:
        moved_bounds = PhysicalBounds(left=300, top=200, right=760, bottom=520)
        resolver.target = replace(fg_target, bounds=moved_bounds)
        obs2 = replace(
            obs1,
            observation_id="obs-act-2",
            elements=(
                replace(obs1.elements[0], physical_bounds=PhysicalBounds(left=340, top=250, right=420, bottom=285)),
            ),
        )
        obs_svc.uia.observe_active_window = lambda **_kw: obs2  # type: ignore[method-assign]

    clicks: list[tuple[int, int]] = []
    receipt = obs_svc.interaction.execute_target_action(
        session_id="act-smoke",
        target_reference=ref,
        requested_action="click",
        authorization_id=auth.authorization_id,
        mouse_clicker=lambda *, x, y, hwnd: (clicks.append((x, y)), {"mechanism": "physical_click", "submitted": True})[1],
        postcondition_checker=lambda _rec: (True, "Applied count incremented from 0 to 1."),
    )
    return {
        "mode": "synthetic",
        "status": "PASSED" if (receipt.verification_status == "VERIFIED" and receipt.click_count_submitted == 1) else "FAILED",
        "geometry_refreshed": receipt.geometry_refreshed,
        "click_coordinates": clicks[0] if clicks else None,
        "receipt": receipt.to_dict(),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Part 8.4 screen action smoke test.")
    parser.add_argument("--synthetic", action="store_true")
    parser.add_argument("--real-windows", action="store_true")
    parser.add_argument("--local-browser-fixture", action="store_true")
    parser.add_argument("--move-before-click", action="store_true")
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    if args.real_windows or args.local_browser_fixture:
        payload = {"mode": "live", "status": "VERIFICATION_PENDING", "message": "Live interactive execution requires explicit interactive Windows/Playwright session."}
        print(json.dumps(payload, indent=2) if args.json else payload["message"])
        return 3

    payload = run_synthetic_action_smoke(move_before_click=bool(args.move_before_click or True))
    print(json.dumps(payload, indent=2) if args.json else f"Action Smoke: {payload['status']} refreshed={payload['geometry_refreshed']}")
    return 0 if payload["status"] == "PASSED" else 1


if __name__ == "__main__":
    raise SystemExit(main())
