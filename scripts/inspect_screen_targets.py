"""Read-only inspector for Part 8.4 screen target selection status & capabilities."""

from __future__ import annotations

import argparse
import json

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.vision.diagnostics import collect_vision_diagnostics


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Inspect Part 8.4 screen target selection.")
    parser.add_argument("--status", action="store_true")
    parser.add_argument("--capabilities", action="store_true")
    parser.add_argument("--limits", action="store_true")
    parser.add_argument("--policies", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    cfg = ConfigurationManager().load().config
    diag = collect_vision_diagnostics(config=cfg)
    payload = {
        "targeting": diag.get("targeting", {}),
        "supported_backends": ["uia", "browser_dom", "ocr"],
    }
    if args.json:
        print(json.dumps(payload, indent=2))
    else:
        tgt = payload["targeting"]
        print(f"Targeting enabled={tgt.get('enabled')} semantic_clicking={tgt.get('enable_semantic_clicking')} mode={tgt.get('execution_mode')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
