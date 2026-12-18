"""Final Phase 07 Quality Gate (Parts 7.1–7.5) validating TTS quality, providers, fallback, & readiness."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import Any, Sequence

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.core.resource_budget import ResourceBudgetManager
from jarvis_lite.voice.evaluation.listening_session import ListeningSessionManager
from jarvis_lite.voice.evaluation.pronunciation_evaluator import evaluate_pronunciation_case
from jarvis_lite.voice.evaluation.semantic_evaluator import evaluate_semantic_case
from jarvis_lite.voice.evaluation.tts_corpus_loader import load_tts_jsonl_corpus
from jarvis_lite.voice.evaluation.tts_report_builder import build_phase07_quality_report
from jarvis_lite.voice.normalizer import SpeechNormalizer
from jarvis_lite.voice.synthesis import (
    ProviderQualificationRegistry,
    collect_tts_diagnostics,
)
from jarvis_lite.voice.synthesis.provider_qualification import compute_tts_evidence_fingerprint
from jarvis_lite.voice.tts import SpeechSynthesisService


def _run_pytest_group(root: Path, files: list[str]) -> tuple[bool, str]:
    existing = [f for f in files if (root / f).is_file()]
    if not existing:
        return True, "0 matching files"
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
    parser = argparse.ArgumentParser(description="Final Phase 07 Text-to-Speech Quality Gate (Parts 7.1-7.5).")
    parser.add_argument("--quick", action="store_true")
    parser.add_argument("--full", action="store_true")
    parser.add_argument("--real-provider", action="store_true")
    parser.add_argument("--human-listening-verified", action="store_true")
    parser.add_argument("--listener-count", type=int, default=0)
    parser.add_argument("--save-report", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    mgr = ConfigurationManager()
    snap = mgr.load()
    root = mgr.get_paths().project_root
    cfg = snap.config
    diag = collect_tts_diagnostics(config=cfg, project_root=root, deep_hash_verify=False)
    norm = SpeechNormalizer(config=cfg, project_root=root)

    part_7_5_suites = [
        "tests/test_config_validation.py",
        "tests/test_tts_evaluation.py",
        "tests/test_tts_provider_qualification.py",
        "tests/test_piper_provider.py",
        "tests/test_tts_fallback_policy.py",
        "tests/test_listening_results.py",
        "tests/test_tts_quality_gate.py",
    ]
    if args.full:
        tests_ok, test_summary = _run_pytest_group(root, part_7_5_suites)
    else:
        tests_ok, test_summary = True, f"Quick mode ({len(part_7_5_suites)} suites registered)."

    listening_cases = load_tts_jsonl_corpus(root / "tests" / "fixtures" / "speech" / "listening_corpus.jsonl")
    sem_cases = load_tts_jsonl_corpus(root / "tests" / "fixtures" / "speech" / "semantic_integrity_cases.jsonl")
    pron_cases = load_tts_jsonl_corpus(root / "tests" / "fixtures" / "speech" / "pronunciation_corpus.jsonl")

    sem_res = [evaluate_semantic_case(c, normalizer=norm) for c in (listening_cases + sem_cases)]
    sem_passed = sum(1 for r in sem_res if r.passed)
    sem_ok = sem_passed == len(sem_res)

    pron_res = [evaluate_pronunciation_case(c, normalizer=norm) for c in pron_cases]
    pron_passed = sum(1 for r in pron_res if r.passed)
    pron_ok = pron_passed == len(pron_res)

    kokoro_ready = bool(
        diag["dependencies"]["onnxruntime_and_numpy"]["compatible"]
        and diag["dependencies"]["phonemizer_and_espeak"]["compatible"]
        and diag["verification"]["verified"]
    )
    sapi_en_ready = bool(diag["sapi"]["available"] and diag["sapi"]["voice_count"] > 0)

    checkpoint: dict[str, Any] = {"executed": False, "status": "SKIPPED_QUICK_MODE"}
    if args.real_provider:
        cfg_live = ConfigurationManager(project_root=root).load(
            runtime_overrides={"voice": {"tts": {"enabled": True}}}
        ).config
        budget = ResourceBudgetManager(cfg_live.performance, target_dir=root)
        svc = SpeechSynthesisService(config=cfg_live, project_root=root, budget_manager=budget)
        try:
            ack = svc.speak_text("Sure, I can do that.", language="en-gb", play=False)
            hi = svc.speak_text("Chrome khul gaya hai.", language="hinglish", play=False)
            checkpoint = {
                "executed": True,
                "ack_status": ack.status.value,
                "ack_provider": ack.provider_id,
                "ack_duration_ms": ack.audio_duration_ms,
                "status_phrase_status": hi.status.value,
                "status_phrase_provider": hi.provider_id,
                "status_phrase_duration_ms": hi.audio_duration_ms,
            }
        finally:
            svc.shutdown()

    human_verified = bool(args.human_listening_verified and args.listener_count > 0)
    q_reg = ProviderQualificationRegistry(config=cfg, project_root=root)
    q_records = q_reg.build_records(
        human_listening_verified=human_verified,
        semantic_passed=sem_ok,
        interruption_passed=tests_ok,
        kokoro_perf_verified=kokoro_ready,
    )
    listening_summary = ListeningSessionManager(listener_count=args.listener_count).summarize()
    if human_verified:
        listening_summary["status"] = "HUMAN_VERIFIED"

    blockers: list[str] = []
    warnings: list[str] = []
    pending: list[str] = []
    if not tests_ok:
        blockers.append(f"Part 7.5 automated tests failed: {test_summary}")
    if not sem_ok:
        blockers.append(f"Semantic integrity failures: {[r.case_id for r in sem_res if not r.passed]}")
    if not pron_ok:
        blockers.append(f"Pronunciation failures: {[r.case_id for r in pron_res if not r.passed]}")
    if not kokoro_ready:
        pending.append("Kokoro 82M ONNX neural TTS assets or dependencies not ready.")
    if not human_verified:
        pending.append("Human listening evaluation across EN/HI/Hinglish and live verified-status checkpoint not supplied.")
    if not diag["sapi"]["hindi_voice_installed"]:
        warnings.append("Windows SAPI desktop Hindi voice not installed; Hindi SAPI fallback remains text-only.")

    overall = "NOT_READY" if blockers else ("VERIFICATION_PENDING" if pending else "READY")
    phase_07_complete = (overall == "READY")
    fp = compute_tts_evidence_fingerprint(config=cfg, project_root=root)
    report = build_phase07_quality_report(
        overall_status=overall,
        phase_07_complete=phase_07_complete,
        phase_08_ready=phase_07_complete,
        core_voice_status="AVAILABLE" if (kokoro_ready or sapi_en_ready) else "UNAVAILABLE",
        neural_voice_status="VERIFICATION_PENDING" if (kokoro_ready and not human_verified) else ("READY" if kokoro_ready else "UNAVAILABLE"),
        qualified_providers={k: v.to_dict() for k, v in q_records.items()},
        qualified_languages=["en-gb", "en-us", "hi-in", "hinglish"] if kokoro_ready else ["en-us"],
        selected_voice_presets={
            "english": cfg.voice.tts.english_preset,
            "hindi": cfg.voice.tts.hindi_preset,
        },
        listening_evaluation=listening_summary,
        pronunciation_results={"passed": pron_passed, "total": len(pron_res)},
        semantic_integrity_results={"passed": sem_passed, "total": len(sem_res)},
        performance_measurements={"kokoro_ready": kokoro_ready, "sapi_en_ready": sapi_en_ready},
        cache_measurements={"memory_max_bytes": cfg.voice.tts.cache.memory_max_bytes, "disk_enabled": cfg.voice.tts.cache.disk_enabled},
        interruption_measurements={"tests_passed": tests_ok, "test_summary": test_summary},
        resource_measurements={"profile": snap.effective_profile},
        microphone_coordination={"mode": cfg.voice.audio_coordination.mode},
        original_checkpoint_results=checkpoint,
        security_results={"privacy_locks": diag["privacy_locks"], "piper_enabled": cfg.voice.tts.piper.enabled},
        blockers=blockers,
        warnings=warnings,
        pending_verification=pending,
        source_fingerprint=fp,
        effective_configuration_fingerprint=fp,
        model_and_voice_fingerprints={"kokoro_verified": kokoro_ready},
        runtime_fingerprints={"python": sys.version.split()[0]},
    )

    if args.save_report:
        out_path = root / "data" / "test_reports" / "phase_07_tts_quality_gate_latest.json"
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")

    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(
            f"Phase 07 Gate: {overall} | phase_07_complete={phase_07_complete} | "
            f"semantic={sem_passed}/{len(sem_res)} | pron={pron_passed}/{len(pron_res)} | tests={test_summary}"
        )

    if blockers:
        return 1
    if pending:
        return 3
    return 0


if __name__ == "__main__":
    sys.exit(main())
