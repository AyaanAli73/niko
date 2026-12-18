"""Prepare and verify offline Tesseract OCR assets and manifest hashes (Part 8.3)."""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
from pathlib import Path
from typing import Any

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.vision.visual.tesseract_assets import (
    probe_tesseract_runtime,
    resolve_tessdata_dir,
    verify_tessdata_assets,
)


def _project_root() -> Path:
    return Path(__file__).resolve().parents[1]


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def build_plan(config: Any) -> dict[str, Any]:
    root = _project_root()
    manifest_path = root / "models" / "ocr" / "manifest.example.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.is_file() else {}
    tessdata_dir = resolve_tessdata_dir(config)
    runtime = probe_tesseract_runtime(config)
    assets = verify_tessdata_assets(config, language_mode=config.screen.ocr.language)
    return {
        "automatic_downloads": config.screen.ocr.automatic_downloads,
        "runtime": runtime,
        "tessdata_dir": str(tessdata_dir),
        "assets": assets,
        "manifest": manifest,
        "manual_instructions": [
            "1. Install Pillow (Python 3.14 x64 wheel) from requirements/vision-ocr.txt when explicitly approved.",
            "2. Place UB-Mannheim Tesseract 5.x runtime at runtimes/tesseract/tesseract.exe (or install to Program Files).",
            "3. Place eng.traineddata and hin.traineddata from tessdata_fast into models/ocr/tessdata/.",
            "4. Run python -m scripts.prepare_ocr_assets --verify --json to confirm.",
        ],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Prepare and verify offline Tesseract OCR assets.")
    parser.add_argument("--plan", action="store_true", help="Show asset preparation plan.")
    parser.add_argument("--verify", action="store_true", help="Verify local Tesseract runtime and tessdata.")
    parser.add_argument("--download", action="store_true", help="Disabled unless automatic_downloads=true.")
    parser.add_argument("--offline-import", type=str, default="", help="Import local folder containing eng.traineddata / hin.traineddata.")
    parser.add_argument("--json", action="store_true", help="Emit JSON output.")
    args = parser.parse_args(argv)

    cfg = ConfigurationManager().load().config
    if args.download and not cfg.screen.ocr.automatic_downloads:
        payload = {
            "status": "BLOCKED",
            "error_code": "OCR_DISABLED",
            "message": "Automatic downloads are disabled ([screen.ocr].automatic_downloads = false).",
        }
        print(json.dumps(payload, indent=2) if args.json else payload["message"])
        return 2

    if args.offline_import:
        src = Path(args.offline_import)
        dst = resolve_tessdata_dir(cfg)
        dst.mkdir(parents=True, exist_ok=True)
        imported: list[str] = []
        for code in ("eng", "hin"):
            candidate = src / f"{code}.traineddata"
            if candidate.is_file():
                target = dst / f"{code}.traineddata"
                shutil.copy2(candidate, target)
                imported.append(f"{code}.traineddata:{_sha256(target)}")
        payload = {"status": "IMPORTED", "tessdata_dir": str(dst), "imported": imported}
        print(json.dumps(payload, indent=2) if args.json else f"Imported: {imported}")
        return 0

    plan = build_plan(cfg)
    if args.verify:
        ready = bool(plan["runtime"].get("available") and plan["assets"].get("available"))
        plan["status"] = "VERIFIED" if ready else "VERIFICATION_PENDING"
        print(json.dumps(plan, indent=2) if args.json else f"OCR Assets: {plan['status']}")
        return 0 if ready else 3

    print(json.dumps(plan, indent=2) if args.json else "\n".join(plan["manual_instructions"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
