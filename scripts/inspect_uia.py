"""Inspect Part 8.1 Windows UI Automation status, limits, policies, or explicit active window."""

from __future__ import annotations

import argparse
import json
import sys
import time

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.config.paths import resolve_project_root
from jarvis_lite.vision import ScreenObserverService, collect_vision_diagnostics


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Inspect Phase 08 Part 8.1 UIA diagnostics.")
    parser.add_argument("--status", action="store_true")
    parser.add_argument("--capabilities", action="store_true")
    parser.add_argument("--limits", action="store_true")
    parser.add_argument("--policies", action="store_true")
    parser.add_argument("--active", action="store_true", help="Explicitly observe foreground window.")
    parser.add_argument("--delay-seconds", type=float, default=0.0)
    parser.add_argument("--max-depth", type=int, default=None)
    parser.add_argument("--max-elements", type=int, default=None)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    root = resolve_project_root()
    cfg = ConfigurationManager(project_root=root).load().config
    diag = collect_vision_diagnostics(config=cfg)
    payload: dict[str, object] = {"diagnostics": diag}

    if args.active:
        if args.delay_seconds > 0:
            time.sleep(min(10.0, float(args.delay_seconds)))
        cfg_act = ConfigurationManager(project_root=root).load(
            runtime_overrides={"screen": {"enabled": True}}
        ).config
        obs_svc = ScreenObserverService(config=cfg_act)
        try:
            obs = obs_svc.inspect_active_window(
                max_depth=args.max_depth,
                max_elements=args.max_elements,
            )
            payload["active_observation"] = obs.to_safe_dict()
        finally:
            obs_svc.shutdown()

    if args.json:
        print(json.dumps(payload, indent=2))
        return 0

    print("JARVIS Lite — Windows UI Automation Diagnostics (Part 8.1)")
    print(f"Enabled        : {diag['enabled']} | Backend: {diag['backend']} | UIA Available: {diag['uia_available']}")
    if args.limits:
        print(f"Limits         : {diag['limits']}")
    if args.policies or args.capabilities:
        print(f"Privacy Locks  : {diag['privacy_locks']}")
    if args.active and "active_observation" in payload:
        ao = payload["active_observation"]
        print(f"Observation    : status={ao['status']} title={ao['safe_window_title']} retained={ao['retained_element_count']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
