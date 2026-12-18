"""Inspect Part 8.1 ScreenObserverService policies, status, and reference store (read-only)."""

from __future__ import annotations

import argparse
import json
import sys

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.config.paths import resolve_project_root
from jarvis_lite.vision import ScreenObserverService, collect_vision_diagnostics


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Inspect Part 8.1 ScreenObserverService state.")
    parser.add_argument("--status", action="store_true")
    parser.add_argument("--policies", action="store_true")
    parser.add_argument("--references", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    root = resolve_project_root()
    cfg = ConfigurationManager(project_root=root).load().config
    svc = ScreenObserverService(config=cfg)
    try:
        payload = {
            "status": svc.get_status(),
            "diagnostics": collect_vision_diagnostics(config=cfg),
        }
        if args.json:
            print(json.dumps(payload, indent=2))
        else:
            st = payload["status"]
            print(f"ScreenObserver : enabled={st['enabled']} uia_available={st['uia_available']} refs={st['references']}")
        return 0
    finally:
        svc.shutdown()


if __name__ == "__main__":
    sys.exit(main())
