"""Developer human listening test utility for Part 7.5 (never fabricates ratings)."""

from __future__ import annotations

import argparse
import json
import sys

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.config.paths import resolve_project_root
from jarvis_lite.core.resource_budget import ResourceBudgetManager
from jarvis_lite.voice.evaluation.listening_session import ListeningSessionManager
from jarvis_lite.voice.evaluation.tts_corpus_loader import load_tts_jsonl_corpus
from jarvis_lite.voice.evaluation.tts_models import ListeningRating
from jarvis_lite.voice.tts import SpeechSynthesisService


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run Part 7.5 developer listening evaluation.")
    parser.add_argument("--language", default="en")
    parser.add_argument("--provider", default="auto")
    parser.add_argument("--voice", default="")
    parser.add_argument("--speed", type=float, default=1.0)
    parser.add_argument("--limit", type=int, default=3)
    parser.add_argument("--interactive", action="store_true")
    parser.add_argument("--play", action="store_true")
    parser.add_argument("--record-ratings", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    root = resolve_project_root()
    cases = [
        c for c in load_tts_jsonl_corpus(root / "tests" / "fixtures" / "speech" / "listening_corpus.jsonl")
        if c.locale == args.language
    ][: max(1, int(args.limit))]

    if not args.play and not args.interactive:
        summary = ListeningSessionManager(listener_count=0).summarize()
        payload = {
            "mode": "dry_preview",
            "selected_language": args.language,
            "sample_cases": [c.case_id for c in cases],
            "listening_summary": summary,
        }
        print(json.dumps(payload, indent=2) if args.json else f"Listening Preview ({len(cases)} cases): {summary['status']}")
        return 0

    cfg = ConfigurationManager(project_root=root).load(
        runtime_overrides={"voice": {"tts": {"enabled": True, "provider": args.provider, "speed": args.speed}}}
    ).config
    budget = ResourceBudgetManager(cfg.performance, target_dir=root)
    svc = SpeechSynthesisService(config=cfg, project_root=root, budget_manager=budget)
    session = ListeningSessionManager(listener_count=1 if (args.interactive and args.record_ratings) else 0)
    try:
        for case in cases:
            print(f"[{case.case_id}] Synthesizing ({case.locale}): {case.source_text}")
            res = svc.speak_text(
                case.source_text,
                language=case.locale,
                voice_id=args.voice,
                speed=args.speed,
                play=bool(args.play),
            )
            print(f"  -> status={res.status.value} provider={res.provider_id} dur={res.audio_duration_ms}ms")
            if args.interactive and args.record_ratings:
                heard = input("  What did you hear? ").strip()
                scores = [int(input(f"  {dim} (1-5): ").strip()) for dim in ("Intelligibility", "Naturalness", "Pronunciation", "Pacing", "Clarity")]
                session.add_rating(
                    ListeningRating(
                        case_id=case.case_id,
                        provider_id=res.provider_id,
                        voice_id=res.voice_id,
                        speed=args.speed,
                        language_strategy=cfg.voice.tts.code_switching.strategy,
                        intelligibility=scores[0],
                        naturalness=scores[1],
                        pronunciation=scores[2],
                        pacing=scores[3],
                        clarity=scores[4],
                        heard_summary=heard,
                    )
                )
        summary = session.summarize()
        print(json.dumps(summary, indent=2) if args.json else f"Listening Session Summary: {summary}")
        return 0
    finally:
        svc.shutdown()


if __name__ == "__main__":
    sys.exit(main())
