"""Evaluate Part 7.5 listening corpus semantic integrity, pronunciation, and optional live synthesis."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.config.paths import resolve_project_root
from jarvis_lite.core.resource_budget import ResourceBudgetManager
from jarvis_lite.voice.evaluation.pronunciation_evaluator import evaluate_pronunciation_case
from jarvis_lite.voice.evaluation.semantic_evaluator import evaluate_semantic_case
from jarvis_lite.voice.evaluation.tts_corpus_loader import load_tts_jsonl_corpus
from jarvis_lite.voice.normalizer import SpeechNormalizer
from jarvis_lite.voice.tts import SpeechSynthesisService


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Evaluate Phase 07 Part 7.5 TTS semantic & pronunciation quality.")
    parser.add_argument("--quick", action="store_true")
    parser.add_argument("--full", action="store_true")
    parser.add_argument("--language", default="")
    parser.add_argument("--real-provider", action="store_true")
    parser.add_argument("--save-report", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    root = resolve_project_root()
    cfg = ConfigurationManager(project_root=root).load().config
    norm = SpeechNormalizer(config=cfg, project_root=root)

    listening = load_tts_jsonl_corpus(root / "tests" / "fixtures" / "speech" / "listening_corpus.jsonl")
    sem_cases = load_tts_jsonl_corpus(root / "tests" / "fixtures" / "speech" / "semantic_integrity_cases.jsonl")
    pron_cases = load_tts_jsonl_corpus(root / "tests" / "fixtures" / "speech" / "pronunciation_corpus.jsonl")

    if args.language:
        listening = [c for c in listening if c.locale == args.language]
    if args.quick and not args.full:
        listening = listening[:12]

    sem_results = [evaluate_semantic_case(c, normalizer=norm) for c in (listening + sem_cases)]
    sem_passed = sum(1 for r in sem_results if r.passed)
    pron_results = [evaluate_pronunciation_case(c, normalizer=norm) for c in pron_cases]
    pron_passed = sum(1 for r in pron_results if r.passed)

    real_synth: dict[str, Any] = {}
    if args.real_provider:
        cfg_en = ConfigurationManager(project_root=root).load(
            runtime_overrides={"voice": {"tts": {"enabled": True}}}
        ).config
        budget = ResourceBudgetManager(cfg_en.performance, target_dir=root)
        svc = SpeechSynthesisService(config=cfg_en, project_root=root, budget_manager=budget)
        try:
            for tag, txt, lang in (
                ("en", "Sure, I can do that.", "en-gb"),
                ("hi", "गूगल क्रोम खुल गया है।", "hi-in"),
                ("hinglish", "Sir, Chrome khul gaya hai.", "hinglish"),
            ):
                r = svc.speak_text(txt, language=lang, play=False)
                real_synth[tag] = {
                    "status": r.status.value,
                    "provider_id": r.provider_id,
                    "audio_duration_ms": r.audio_duration_ms,
                    "synthesis_duration_ms": r.synthesis_duration_ms,
                }
        finally:
            svc.shutdown()

    payload = {
        "listening_corpus_count": len(listening),
        "semantic_total": len(sem_results),
        "semantic_passed": sem_passed,
        "semantic_failures": [r.case_id for r in sem_results if not r.passed],
        "pronunciation_total": len(pron_results),
        "pronunciation_passed": pron_passed,
        "pronunciation_failures": [r.case_id for r in pron_results if not r.passed],
        "real_provider_samples": real_synth,
    }
    if args.save_report:
        out = Path(root) / "data" / "test_reports" / "tts_quality_eval_latest.json"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    if args.json:
        print(json.dumps(payload, indent=2))
    else:
        print(
            f"TTS Quality Eval: semantic={sem_passed}/{len(sem_results)} | "
            f"pronunciation={pron_passed}/{len(pron_results)}"
        )
    return 0 if (sem_passed == len(sem_results) and pron_passed == len(pron_results)) else 1


if __name__ == "__main__":
    sys.exit(main())
