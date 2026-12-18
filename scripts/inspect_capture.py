"""Read-only inspector for Part 8.3 screenshot capture configuration and capabilities."""

from __future__ import annotations

import argparse
import json

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.vision.diagnostics import collect_vision_diagnostics


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Inspect Part 8.3 screenshot capture configuration.")
    parser.add_argument("--status", action="store_true")
    parser.add_argument("--capabilities", action="store_true")
    parser.add_argument("--coordinate-spaces", action="store_true")
    parser.add_argument("--limits", action="store_true")
    parser.add_argument("--policies", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    cfg = ConfigurationManager().load().config
    diag = collect_vision_diagnostics(config=cfg)
    cap = diag.get("capture", {})

    payload = {
        "capture": cap,
        "coordinate_spaces": [
            "physical_screen_pixels",
            "original_image_pixels",
            "processed_image_pixels",
        ],
    }
    if args.json:
        print(json.dumps(payload, indent=2))
    else:
        print(
            f"Capture enabled={cap.get('enabled')} backend={cap.get('backend')} "
            f"deps={cap.get('dependencies_available')} save_screenshots={cap.get('save_screenshots')}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
