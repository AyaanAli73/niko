"""Phase 08 Part 8.3 Screenshot Capture & Offline OCR Quality Gate."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.vision.diagnostics import collect_vision_diagnostics
from jarvis_lite.vision.visual.tesseract_assets import verify_tessdata_assets
from scripts.benchmark_ocr import run_synthetic_benchmark
from scripts.ocr_smoke_test import run_fixture_smoke
from scripts.screenshot_smoke_test import run_synthetic_smoke


def evaluate_quality_gate(full: bool = False) -> tuple[int, dict[str, Any]]:
    cfg = ConfigurationManager().load().config
    diag = collect_vision_diagnostics(config=cfg)
    cap = diag.get("capture", {})
    ocr = diag.get("ocr", {})

    privacy_ok = bool(
        not cfg.screen.capture.enabled
        and not cfg.screen.ocr.enabled
        and not cfg.screen.capture.save_screenshots
        and not cfg.screen.ocr.privacy.save_processed_images
        and not cfg.screen.ocr.privacy.save_raw_ocr_output
        and not cfg.screen.ocr.privacy.allow_temporary_image_files
        and not cfg.screen.ocr.privacy.allow_cloud_ocr
        and not cfg.screen.ocr.automatic_downloads
        and not cfg.screen.ocr.use_gpu
    )

    cap_smoke = run_synthetic_smoke()
    ocr_smoke = run_fixture_smoke()
    bench = run_synthetic_benchmark() if full else {}

    deps_ok = bool(cap.get("dependencies_available"))
    runtime_ok = bool(ocr.get("runtime", {}).get("available"))
    assets_info = verify_tessdata_assets(cfg, language_mode="eng+hin")
    assets_ok = bool(assets_info.get("available"))

    missing_operational: list[str] = []
    if not deps_ok:
        missing_operational.append("pillow_not_installed")
    if not runtime_ok:
        missing_operational.append("tesseract_runtime_missing")
    if not assets_ok:
        missing_operational.append("tessdata_eng_hin_missing")

    structural_ok = bool(
        privacy_ok
        and cap_smoke.get("status") == "PASSED"
        and ocr_smoke.get("status") == "PASSED"
    )

    if not structural_ok:
        status = "FAILED"
        exit_code = 1
    elif missing_operational:
        status = "VERIFICATION_PENDING"
        exit_code = 3
    else:
        status = "PASSED"
        exit_code = 0

    report = {
        "part": "Phase 08 Part 8.3",
        "status": status,
        "exit_code": exit_code,
        "structural_checks_passed": structural_ok,
        "privacy_defaults_locked": privacy_ok,
        "operational_prerequisites": {
            "capture_dependencies_available": deps_ok,
            "tesseract_runtime_available": runtime_ok,
            "tessdata_eng_hin_available": assets_ok,
            "missing": missing_operational,
        },
        "capture_smoke": cap_smoke,
        "ocr_smoke": ocr_smoke,
        "benchmark": bench,
    }
    return exit_code, report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run Phase 08 Part 8.3 OCR quality gate.")
    parser.add_argument("--quick", action="store_true")
    parser.add_argument("--full", action="store_true")
    parser.add_argument("--save-report", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    exit_code, report = evaluate_quality_gate(full=bool(args.full))
    if args.save_report:
        out_dir = Path(__file__).resolve().parents[1] / "logs" / "quality_gates"
        out_dir.mkdir(parents=True, exist_ok=True)
        out_file = out_dir / "part_8_3_ocr_quality_gate.json"
        out_file.write_text(json.dumps(report, indent=2), encoding="utf-8")
        report["report_path"] = str(out_file)

    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(
            f"Part 8.3 Quality Gate: {report['status']} "
            f"(missing={report['operational_prerequisites']['missing']})"
        )
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
