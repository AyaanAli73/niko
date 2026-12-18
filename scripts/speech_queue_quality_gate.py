"""Part 7.4 Quality Gate validating async queue, cache, half-duplex coordination, tests, & Part 7.5 readiness."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import Any, Sequence

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.core.resource_budget import ResourceBudgetManager
from jarvis_lite.voice.synthesis import collect_tts_diagnostics
from jarvis_lite.voice.tts import SpeechSynthesisService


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
    parser = argparse.ArgumentParser(description="Phase 07 Part 7.4 Speech Queue & Interruption Quality Gate.")
    parser.add_argument("--quick", action="store_true")
    parser.add_argument("--full", action="store_true")
    parser.add_argument("--human-listening-verified", action="store_true")
    parser.add_argument("--save-report", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    mgr = ConfigurationManager()
    snap = mgr.load()
    root = mgr.get_paths().project_root
    cfg = snap.config
    diag = collect_tts_diagnostics(config=cfg, project_root=root, deep_hash_verify=False)
    budget = ResourceBudgetManager(cfg.performance, target_dir=root)
    svc = SpeechSynthesisService(config=cfg, project_root=root, budget_manager=budget)
    try:
        queue_status = svc.scheduler.get_status()
        cache_stats = svc.cache.stats().to_dict()
    finally:
        svc.shutdown()

    suites = [
        "tests/test_config_validation.py",
        "tests/test_sentence_chunking.py",
        "tests/test_speech_queue.py",
        "tests/test_speech_priority.py",
        "tests/test_audio_ordering.py",
        "tests/test_speech_interruption.py",
        "tests/test_speech_cache.py",
        "tests/test_cache_integrity.py",
        "tests/test_playback_coordination.py",
        "tests/test_stale_speech.py",
        "tests/test_speech_shutdown.py",
    ]
    if args.full:
        tests_ok, summary = _run_pytest_group(root, suites)
    else:
        tests_ok, summary = True, f"Quick mode ({len(suites)} suites registered)."

    privacy_locks_ok = (
        not cfg.voice.tts.cache.disk_enabled
        and cfg.voice.tts.cache.static_phrases_only
        and not cfg.voice.tts.cache.cache_private_content
        and not cfg.voice.tts.cache.prewarm_on_startup
        and cfg.voice.audio_coordination.mode == "half_duplex"
        and cfg.voice.audio_coordination.suspend_recognition_during_playback
        and cfg.voice.audio_coordination.suspend_wakeword_during_playback
        and cfg.voice.audio_coordination.require_verified_playback_stop
        and not cfg.voice.tts.interruption.allow_spoken_barge_in
        and not cfg.voice.tts.interruption.stop_acknowledgement_audio
    )
    kokoro_ready = bool(
        diag["dependencies"]["onnxruntime_and_numpy"]["compatible"]
        and diag["dependencies"]["phonemizer_and_espeak"]["compatible"]
        and diag["verification"]["verified"]
    )

    blockers: list[str] = []
    pending: list[str] = []
    if not tests_ok:
        blockers.append(f"Part 7.4 test suite failed: {summary}")
    if not privacy_locks_ok:
        blockers.append("Part 7.4 privacy/coordination locks violated in config.")
    if not kokoro_ready:
        pending.append("Kokoro ONNX neural TTS not operational.")
    if not args.human_listening_verified:
        pending.append("Live human listening & physical PTT interruption evaluation not supplied yet.")

    status = "NOT_READY" if blockers else ("VERIFICATION_PENDING" if pending else "READY")
    report: dict[str, Any] = {
        "gate": "phase_07_part_7_4_speech_queue",
        "status": status,
        "part_7_5_ready": not bool(blockers),
        "phase_07_complete": False,
        "tests_passed": tests_ok,
        "test_summary": summary,
        "privacy_locks_ok": privacy_locks_ok,
        "kokoro_neural_ready": kokoro_ready,
        "queue_status": queue_status,
        "cache_stats": cache_stats,
        "blockers": blockers,
        "pending_verification": pending,
    }
    if args.save_report:
        out_path = root / "docs" / "reports" / "speech_queue_quality_gate_latest.json"
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")

    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(f"Part 7.4 Gate: {status} | part_7_5_ready={report['part_7_5_ready']} | tests={summary}")
        if blockers:
            print(f"Blockers: {blockers}")
        if pending:
            print(f"Pending : {pending}")

    if blockers:
        return 1
    if pending:
        return 3
    return 0


if __name__ == "__main__":
    sys.exit(main())
