"""Preview a screen target selection and action plan without clicking (Part 8.4)."""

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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Preview Part 8.4 screen action without clicking.")
    parser.add_argument("--fixture", action="store_true")
    parser.add_argument("--target", type=str, default="Apply")
    parser.add_argument("--role", type=str, default="BUTTON")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    cfg = ConfigurationManager().load().config
    obs_svc = ScreenObserverService(config=cfg)
    if args.fixture or True:
        win_obs = WindowObservation(
            observation_id="obs-preview-1",
            request_id="req-prev",
            session_id="preview",
            source_backend="uia",
            status=ObservationStatus.OBSERVED,
            target_hwnd=101,
            target_pid=202,
            application_id="native_fixture.py",
            safe_window_title="JARVIS Part 8.4 Native Fixture",
            target_identity_fingerprint="fp-prev-1",
            expires_at="2099-01-01T00:00:00+00:00",
            elements=(
                UIElementObservation(
                    element_reference="E001",
                    parent_reference=None,
                    control_type=CanonicalControlType(args.role),
                    native_control_type_id=50000,
                    safe_name=args.target,
                    automation_id="apply_btn",
                    framework_id="Win32",
                    class_name="Button",
                    physical_bounds=PhysicalBounds(left=150, top=180, right=240, bottom=215),
                    state=ControlState(enabled=True, offscreen=False),
                    privacy_classification=PrivacyClassification.PUBLIC_CHROME,
                    reference_eligible=True,
                    depth=1,
                    observed_at="2026-12-17T00:00:00+00:00",
                    identity_evidence=ElementIdentityEvidence(
                        session_id="preview",
                        observation_id="obs-preview-1",
                        target_hwnd=101,
                        target_pid=202,
                        target_process_creation_time="t0",
                        automation_id="apply_btn",
                    ),
                ),
            ),
        )
        obs_svc.uia.store.put(win_obs)
        res = obs_svc.interaction.find_target(f"{args.target} {args.role}", session_id="preview")
        preview = (
            obs_svc.interaction.preview_action(
                session_id="preview",
                target_reference=res.selected_target.target_reference,
            ).to_dict()
            if res.selected_target
            else None
        )
        payload = {"discovery": res.to_safe_dict(), "preview": preview}
        print(json.dumps(payload, indent=2) if args.json else f"Preview: {preview}")
        return 0 if preview else 1


if __name__ == "__main__":
    raise SystemExit(main())
