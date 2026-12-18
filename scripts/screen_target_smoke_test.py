"""Synthetic and optional live screen-target discovery smoke test (Part 8.4)."""

from __future__ import annotations

import argparse
import json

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


def run_synthetic_target_smoke() -> dict[str, object]:
    cfg = ConfigurationManager().load().config
    obs_svc = ScreenObserverService(config=cfg)
    win_obs = WindowObservation(
        observation_id="obs-tgt-1",
        request_id="req-smoke",
        session_id="smoke",
        source_backend="uia",
        status=ObservationStatus.OBSERVED,
        target_hwnd=111,
        target_pid=222,
        application_id="notepad.exe",
        safe_window_title="Smoke Window",
        target_identity_fingerprint="fp-111",
        expires_at="2099-01-01T00:00:00+00:00",
        elements=(
            UIElementObservation(
                element_reference="E001",
                parent_reference=None,
                control_type=CanonicalControlType.BUTTON,
                native_control_type_id=50000,
                safe_name="Settings",
                automation_id="settings_btn",
                framework_id="Win32",
                class_name="Button",
                physical_bounds=PhysicalBounds(left=120, top=120, right=200, bottom=150),
                state=ControlState(enabled=True, offscreen=False),
                privacy_classification=PrivacyClassification.PUBLIC_CHROME,
                reference_eligible=True,
                depth=1,
                observed_at="2026-12-17T00:00:00+00:00",
                identity_evidence=ElementIdentityEvidence(
                    session_id="smoke",
                    observation_id="obs-tgt-1",
                    target_hwnd=111,
                    target_pid=222,
                    target_process_creation_time="t0",
                    automation_id="settings_btn",
                ),
            ),
        ),
    )
    obs_svc.uia.store.put(win_obs)
    res_hi = obs_svc.interaction.find_target("सेटिंग्स बटन ढूंढो", session_id="smoke")
    res_neg = obs_svc.interaction.find_target("Settings par click mat karo", session_id="smoke")
    return {
        "mode": "synthetic",
        "status": "PASSED" if (res_hi.selected_target and res_neg.request.negated and res_neg.request.discovery_only) else "FAILED",
        "hindi_alias_selected": res_hi.selected_target.target_reference if res_hi.selected_target else None,
        "negated_discovery_only": res_neg.request.discovery_only,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Part 8.4 target selection smoke test.")
    parser.add_argument("--synthetic", action="store_true")
    parser.add_argument("--real-windows", action="store_true")
    parser.add_argument("--local-browser-fixture", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    if args.real_windows or args.local_browser_fixture:
        payload = {"mode": "live", "status": "VERIFICATION_PENDING", "message": "Interactive desktop/browser execution requires explicit live session."}
        print(json.dumps(payload, indent=2) if args.json else payload["message"])
        return 3

    payload = run_synthetic_target_smoke()
    print(json.dumps(payload, indent=2) if args.json else f"Target Smoke: {payload['status']}")
    return 0 if payload["status"] == "PASSED" else 1


if __name__ == "__main__":
    raise SystemExit(main())
