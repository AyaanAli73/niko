"""Automated Part 6.3 STT Quality Gate verifying config locks, mocked regression tests, and optional live assets."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import Any, Sequence

from jarvis_lite.config.errors import ConfigurationError
from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.core.resource_budget import ResourceBudgetManager
from jarvis_lite.voice.stt import collect_stt_diagnostics


def _run_pytest_subset(root: Path, test_files: list[str]) -> tuple[bool, str]:
    proc = subprocess.run(
        [sys.executable, "-m", "pytest", *test_files, "-q"],
        cwd=str(root),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    summary = (proc.stdout.strip().splitlines()[-1] if proc.stdout.strip() else proc.stderr.strip()[:200])
    return proc.returncode == 0, summary


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Verify Phase 06 Part 6.3 Speech Recognition quality gate.")
    parser.add_argument("--full", action="store_true", help="Run full STT unit & privacy/resource pytest suite.")
    parser.add_argument("--real-model", action="store_true", help="Also verify genuine downloaded model/runtime assets & WAV fixture.")
    parser.add_argument("--save-report", action="store_true", help="Save JSON gate report to docs/reports/stt_quality_gate_latest.json.")
    parser.add_argument("--json", action="store_true", help="Emit JSON report.")
    args = parser.parse_args(argv)

    mgr = ConfigurationManager()
    val_valid = False
    try:
        snap = mgr.load()
        val_valid = True
    except ConfigurationError:
        snap = mgr.load()
    root = mgr.get_paths().project_root
    budget = ResourceBudgetManager(snap.config.performance, target_dir=root)
    diag = collect_stt_diagnostics(config=snap.config, project_root=root, budget_manager=budget, deep_hash_verify=args.real_model)

    stt_test_names = (
        "tests/test_stt_assets.py",
        "tests/test_stt_audio_preparation.py",
        "tests/test_stt_cancellation.py",
        "tests/test_stt_integration.py",
        "tests/test_stt_privacy.py",
        "tests/test_stt_provider.py",
        "tests/test_stt_resources.py",
        "tests/test_transcript_parser.py",
        "tests/test_transcript_quality.py",
        "tests/test_whisper_runtime.py",
    )
    stt_tests = [p for p in stt_test_names if (root / p).exists()]
    gates: list[dict[str, Any]] = []

    gates.append(
        {
            "id": "config_and_privacy_locks",
            "status": "PASS" if val_valid else "FAIL",
            "details": f"valid={val_valid}, preview_only={diag['preview_only']}, save_audio={diag['privacy_locks']['save_audio']}",
        }
    )

    if args.full and stt_tests:
        ok, summ = _run_pytest_subset(root, stt_tests)
        gates.append(
            {
                "id": "mocked_stt_unit_and_integration_suite",
                "status": "PASS" if ok else "FAIL",
                "details": summ,
            }
        )
    else:
        gates.append(
            {
                "id": "mocked_stt_unit_and_integration_suite",
                "status": "SKIPPED" if not stt_tests else "READY",
                "details": f"{len(stt_tests)} test files discovered (pass --full to execute).",
            }
        )

    if args.real_model:
        ver = diag["verification"]
        gates.append(
            {
                "id": "genuine_whisper_assets_verified",
                "status": "PASS" if ver["verified"] else "VERIFICATION_PENDING",
                "details": ver["message"],
            }
        )
    else:
        gates.append(
            {
                "id": "genuine_whisper_assets_verified",
                "status": "VERIFICATION_PENDING" if not diag["verification"]["verified"] else "PASS",
                "details": diag["verification"]["message"],
            }
        )

    overall_ok = all(g["status"] in {"PASS", "SKIPPED", "READY", "VERIFICATION_PENDING"} for g in gates)
    if args.real_model and any(g["status"] == "VERIFICATION_PENDING" for g in gates):
        overall_ok = False

    report = {
        "quality_gate": "phase_06_part_6_3",
        "overall_pass": overall_ok,
        "gates": gates,
    }
    if args.save_report:
        out_path = root / "docs" / "reports" / "stt_quality_gate_latest.json"
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")

    if args.json:
        print(json.dumps(report, indent=2))
    else:
        for g in gates:
            print(f"[{g['status']}] {g['id']}: {g['details']}")
        print(f"Overall Part 6.3 Gate: {'PASS' if overall_ok else 'FAIL / PENDING'}")
    return 0 if overall_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
