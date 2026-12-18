"""Inspect Part 8.2 managed browser DOM observation status, limits, & privacy locks (read-only)."""

from __future__ import annotations

import argparse
import json
import sys

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.config.paths import resolve_project_root
from jarvis_lite.vision.diagnostics import collect_vision_diagnostics


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Inspect Phase 08 Part 8.2 browser observation state.")
    parser.add_argument("--status", action="store_true")
    parser.add_argument("--capabilities", action="store_true")
    parser.add_argument("--limits", action="store_true")
    parser.add_argument("--policies", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    root = resolve_project_root()
    cfg = ConfigurationManager(project_root=root).load().config
    b_diag = collect_vision_diagnostics(config=cfg)["browser_observation"]

    if args.json:
        print(json.dumps(b_diag, indent=2))
        return 0

    print("JARVIS Lite — Browser DOM Observation Diagnostics (Part 8.2)")
    print(f"Enabled        : {b_diag['enabled']} | Managed Only: {b_diag['managed_session_only']} | Main Frame Only: {b_diag['main_frame_only']}")
    if args.limits:
        print(f"Limits         : {b_diag['limits']}")
    if args.policies or args.capabilities:
        print(f"Privacy Locks  : {b_diag['privacy_locks']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
