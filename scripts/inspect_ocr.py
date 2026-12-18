"""Read-only inspector for Part 8.3 offline Tesseract OCR runtime, assets, and policies."""

from __future__ import annotations

import argparse
import json

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.vision.diagnostics import collect_vision_diagnostics
from jarvis_lite.vision.visual.tesseract_assets import ALLOWED_OCR_LANGUAGES


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Inspect Part 8.3 offline OCR configuration.")
    parser.add_argument("--status", action="store_true")
    parser.add_argument("--runtime", action="store_true")
    parser.add_argument("--assets", action="store_true")
    parser.add_argument("--languages", action="store_true")
    parser.add_argument("--limits", action="store_true")
    parser.add_argument("--policies", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    cfg = ConfigurationManager().load().config
    diag = collect_vision_diagnostics(config=cfg)
    ocr = diag.get("ocr", {})
    payload = {
        "ocr": ocr,
        "allowed_languages": sorted(ALLOWED_OCR_LANGUAGES),
        "limits": {
            "timeout_seconds": cfg.screen.ocr.timeout_seconds,
            "max_output_bytes": cfg.screen.ocr.max_output_bytes,
            "max_words": cfg.screen.ocr.max_words,
            "max_text_characters": cfg.screen.ocr.max_text_characters,
            "observation_ttl_seconds": cfg.screen.ocr.observation_ttl_seconds,
        },
    }
    if args.json:
        print(json.dumps(payload, indent=2))
    else:
        print(
            f"OCR enabled={ocr.get('enabled')} provider={ocr.get('provider')} "
            f"runtime={ocr.get('runtime', {}).get('available')} "
            f"assets={ocr.get('assets', {}).get('available')} lang={ocr.get('language')}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
