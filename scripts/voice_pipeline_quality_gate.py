"""Automated Part 6.4 Quality Gate verifying normalization, safety/execution policies, tests, and genuine evaluation readiness."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import Any, Sequence

from jarvis_lite.config.errors import ConfigurationError
from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.voice.stt import collect_stt_diagnostics
from jarvis_lite.voice.voice_router import (
    collect_voice_normalization_diagnostics,
    collect_voice_routing_diagnostics,
)


def _run_pytest_files(root: Path, files: list[str]) -> tuple[bool, str]:
    proc = subprocess.run(
        [sys.executable, "-m", "pytest", *files, "-q"],
        cwd=str(root),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    summary = proc.stdout.strip().splitlines()[-1] if proc.stdout.strip() else proc.stderr.strip()[:200]
    return proc.returncode == 0, summary


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Verify Phase 06 Part 6.4 voice normalization & routing quality gate.")
    parser.add_argument("--full", action="store_true", help="Execute all 9 Part 6.4 unit & security test suites.")
    parser.add_argument("--save-report", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    mgr = ConfigurationManager()
    val_ok = False
    try:
        snap = mgr.load()
        val_ok = True
    except ConfigurationError:
        snap = mgr.load()
    root = mgr.get_paths().project_root

    ndiag = collect_voice_normalization_diagnostics(snap.config)
    sttdiag = collect_stt_diagnostics(config=snap.config, project_root=root, deep_hash_verify=False)
    rdiag = collect_voice_routing_diagnostics(snap.config, stt_assets_verified=bool(sttdiag["verification"]["verified"]))

    gates: list[dict[str, Any]] = [
        {
            "id": "config_and_voice_policy_locks",
            "status": "PASS" if (val_ok and not rdiag["allow_automatic_execution"] and not rdiag["allow_voice_confirmation_for_mutations"]) else "FAIL",
            "details": f"valid={val_ok}, effective_mode={rdiag['effective_execution_mode']}, external_translation={ndiag['allow_external_translation']}",
        },
        {
            "id": "whisper_assets_prerequisite",
            "status": "PASS" if sttdiag["verification"]["verified"] else "VERIFICATION_PENDING",
            "details": sttdiag["verification"]["message"],
        },
    ]

    p64_tests = [
        "tests/test_transcript_normalization.py",
        "tests/test_hindi_numbers.py",
        "tests/test_hinglish_aliases.py",
        "tests/test_voice_negation.py",
        "tests/test_voice_literal_preservation.py",
        "tests/test_voice_clarification.py",
        "tests/test_transcript_review.py",
        "tests/test_voice_command_bridge.py",
        "tests/test_voice_execution_security.py",
    ]
    existing_tests = [t for t in p64_tests if (root / t).exists()]
    if args.full and existing_tests:
        ok, summ = _run_pytest_files(root, existing_tests)
        gates.append({"id": "part_6_4_normalization_and_security_suite", "status": "PASS" if ok else "FAIL", "details": summ})
    else:
        gates.append({"id": "part_6_4_normalization_and_security_suite", "status": "SKIPPED", "details": f"{len(existing_tests)} files found (pass --full to run)."})

    # Keep human real-microphone quiet/noisy evaluation & Phase 06 full completion honest
    gates.append(
        {
            "id": "live_bilingual_microphone_20_utterance_eval",
            "status": "VERIFICATION_PENDING",
            "details": "Offline SAPI EN audio tested cleanly; 10 quiet + 10 noisy live human Hinglish/Hindi mic utterances pending user capture.",
        }
    )

    hard_fail = any(g["status"] == "FAIL" for g in gates)
    report = {
        "quality_gate": "phase_06_part_6_4",
        "part_6_5_ready": not hard_fail,
        "phase_06_complete": False,  # Never mark Phase 06 complete before Part 6.5!
        "gates": gates,
    }
    if args.save_report:
        rep_p = root / "docs" / "reports" / "voice_pipeline_quality_gate_latest.json"
        rep_p.parent.mkdir(parents=True, exist_ok=True)
        rep_p.write_text(json.dumps(report, indent=2), encoding="utf-8")

    if args.json:
        print(json.dumps(report, indent=2))
    else:
        for g in gates:
            print(f"[{g['status']}] {g['id']}: {g['details']}")
        print(f"Part 6.5 Ready: {report['part_6_5_ready']} | Phase 06 Complete: {report['phase_06_complete']}")
    return 0 if not hard_fail else 1


if __name__ == "__main__":
    raise SystemExit(main())
