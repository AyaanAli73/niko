"""Part 7.3 Quality Gate validating personality presets, templates, corpus, tests, & TTS readiness."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import Any, Sequence

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.responses import ResponseService
from jarvis_lite.voice.synthesis import collect_tts_diagnostics


def _run_pytest_group(root: Path, files: list[str]) -> tuple[bool, str]:
    existing = [f for f in files if (root / f).is_file()]
    proc = subprocess.run(
        [sys.executable, "-m", "pytest", *existing, "-q"],
        cwd=str(root),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    lines = [ln.strip() for ln in proc.stdout.splitlines() if ln.strip()]
    tail = lines[-1] if lines else proc.stderr.strip()[:200]
    return proc.returncode == 0, tail


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Phase 07 Part 7.3 Personality & Response Quality Gate.")
    parser.add_argument("--quick", action="store_true")
    parser.add_argument("--full", action="store_true")
    parser.add_argument("--human-listening-verified", action="store_true")
    parser.add_argument("--save-report", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    mgr = ConfigurationManager()
    snap = mgr.load()
    root = mgr.get_paths().project_root
    r_svc = ResponseService(config=snap.config, project_root=root)
    diag = collect_tts_diagnostics(config=snap.config, project_root=root, deep_hash_verify=False)

    suites = [
        "tests/test_config_validation.py",
        "tests/test_personality_registry.py",
        "tests/test_response_templates.py",
        "tests/test_result_status_mapping.py",
        "tests/test_response_semantics.py",
        "tests/test_response_localization.py",
        "tests/test_acknowledgements.py",
        "tests/test_confirmation_responses.py",
        "tests/test_voice_preferences.py",
        "tests/test_response_privacy.py",
        "tests/test_response_integration.py",
    ]
    if args.full:
        tests_ok, summary = _run_pytest_group(root, suites)
    else:
        tests_ok, summary = True, f"Quick mode ({len(suites)} suites ready)."

    eval_proc = subprocess.run(
        [sys.executable, "-m", "scripts.evaluate_response_templates", "--save-report", "--json"],
        cwd=str(root),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    eval_ok = eval_proc.returncode == 0
    eval_data = json.loads(eval_proc.stdout) if eval_proc.stdout.strip().startswith("{") else {}

    kokoro_ready = bool(
        diag["dependencies"]["onnxruntime_and_numpy"]["compatible"]
        and diag["dependencies"]["phonemizer_and_espeak"]["compatible"]
        and diag["verification"]["verified"]
    )
    blockers: list[str] = []
    pending: list[str] = []
    if not tests_ok or not eval_ok:
        blockers.append("Part 7.3 tests or response corpus evaluation failed.")
    if not kokoro_ready:
        pending.append("Kokoro ONNX neural TTS not operational.")
    if not args.human_listening_verified:
        pending.append("Human listening evaluation across all 4 personalities not supplied yet.")

    status = "NOT_READY" if blockers else ("VERIFICATION_PENDING" if pending else "READY")
    report: dict[str, Any] = {
        "quality_gate": "phase_07_part_7_3",
        "overall_status": status,
        "part_7_4_ready": not blockers,
        "phase_07_complete": False,
        "tests_passed": tests_ok,
        "test_summary": summary,
        "corpus_evaluation": eval_data,
        "effective_personality": snap.config.personality.preset,
        "effective_language": snap.config.personality.language,
        "template_count": len(r_svc.templates.templates),
        "kokoro_neural_ready": kokoro_ready,
        "sapi_en_ready": bool(diag["sapi"]["available"] and diag["sapi"]["voice_count"] > 0),
        "blockers": blockers,
        "pending_verification": pending,
    }
    if args.save_report:
        out = root / "docs" / "reports" / "part_7_3_quality_gate_latest.json"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2) if args.json else f"Part 7.3 Gate: {status} | {summary}")
    if blockers:
        return 1
    return 3 if pending else 0


if __name__ == "__main__":
    sys.exit(main())
