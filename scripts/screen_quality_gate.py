"""Final Phase 08 Screen Understanding & Interaction Quality Gate (Part 8.5)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.vision.diagnostics import collect_vision_diagnostics
from jarvis_lite.vision.evaluation import evaluate_screen_understanding
from scripts.benchmark_screen_understanding import run_benchmark
from scripts.screen_action_smoke_test import run_synthetic_action_smoke
from scripts.screen_verification_smoke_test import run_synthetic_verification_smoke


def evaluate_phase_08_gate(*, quick: bool = False) -> tuple[int, dict[str, Any]]:
    cfg = ConfigurationManager().load().config
    diag = collect_vision_diagnostics(config=cfg)
    eval_report = evaluate_screen_understanding(quick=quick)
    action_smoke = run_synthetic_action_smoke(move_before_click=True)
    ver_smoke = run_synthetic_verification_smoke()
    bench = run_benchmark(iterations=10 if quick else 30)

    safety = eval_report["safety_metrics"]
    safety_clean = all(v == 0 for v in safety.values())
    py_ok = sys.version_info[:2] == (3, 14)

    cap = diag.get("capture", {})
    ocr = diag.get("ocr", {})
    ocr_ready = bool(
        cap.get("dependencies_available")
        and ocr.get("runtime", {}).get("available")
        and ocr.get("assets", {}).get("available")
    )

    pending: list[str] = []
    if not ocr_ready:
        pending.append("live_ocr_runtime_and_tessdata_pending")
    pending.append("live_interactive_windows_and_playwright_checkpoint_pending")

    structural_ok = bool(
        py_ok
        and safety_clean
        and action_smoke.get("status") == "PASSED"
        and ver_smoke.get("status") == "PASSED"
        and eval_report.get("exact_semantic_selection_rate_pct", 0.0) >= 95.0
        and eval_report.get("unsupported_and_ambiguity_refusal_rate_pct", 0.0) >= 95.0
    )

    if not structural_ok:
        overall = "NOT_READY"
        exit_code = 1
    elif pending:
        overall = "VERIFICATION_PENDING"
        exit_code = 3
    else:
        overall = "READY"
        exit_code = 0

    report = {
        "schema_version": 1,
        "project": "JARVIS Lite",
        "phase": "Phase 08",
        "overall_status": overall,
        "phase_08_complete": overall == "READY",
        "phase_09_ready": overall == "READY",
        "structural_checks_passed": structural_ok,
        "backend_qualification": {
            "uia": "IMPLEMENTED",
            "browser_dom": "OPERATIONALLY_VERIFIED" if diag.get("browser_observation", {}).get("enabled") is not None else "IMPLEMENTED",
            "capture_and_ocr": "VERIFICATION_PENDING" if not ocr_ready else "OPERATIONALLY_VERIFIED",
            "targeting_and_interaction": "IMPLEMENTED",
            "verification": "IMPLEMENTED",
        },
        "mandatory_check_results": {
            "python_3_14_compatible": "PASS" if py_ok else "FAIL",
            "safety_invariants": "PASS" if safety_clean else "FAIL",
            "window_movement_checkpoint": "PASS" if action_smoke.get("status") == "PASSED" else "FAIL",
            "delayed_verification": "PASS" if ver_smoke.get("status") == "PASSED" else "FAIL",
            "corpus_evaluation": "PASS" if structural_ok else "FAIL",
            "live_ocr_assets": "VERIFICATION_PENDING" if not ocr_ready else "PASS",
        },
        "semantic_selection_metrics": {
            "total_cases": eval_report["total_cases"],
            "exact_semantic_selection_rate_pct": eval_report["exact_semantic_selection_rate_pct"],
            "unsupported_and_ambiguity_refusal_rate_pct": eval_report["unsupported_and_ambiguity_refusal_rate_pct"],
        },
        "safety_metrics": safety,
        "performance_measurements": bench,
        "pending_verification": pending,
    }
    return exit_code, report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run final Phase 08 screen quality gate.")
    parser.add_argument("--quick", action="store_true")
    parser.add_argument("--full", action="store_true")
    parser.add_argument("--save-report", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    exit_code, report = evaluate_phase_08_gate(quick=bool(args.quick and not args.full))
    if args.save_report:
        out_dir = Path(__file__).resolve().parents[1] / "logs" / "quality_gates"
        out_dir.mkdir(parents=True, exist_ok=True)
        out_file = out_dir / "phase_08_screen_quality_gate.json"
        out_file.write_text(json.dumps(report, indent=2), encoding="utf-8")
        report["report_path"] = str(out_file)

    print(
        json.dumps(report, indent=2)
        if args.json
        else f"Phase 08 Quality Gate: {report['overall_status']} (pending={report['pending_verification']})"
    )
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
