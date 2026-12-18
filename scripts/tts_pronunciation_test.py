"""Controlled pronunciation synthesis & playback test reusing Part 7.1 SpeechSynthesisService."""

from __future__ import annotations

import argparse
import json
import sys

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.config.paths import resolve_project_root
from jarvis_lite.core.resource_budget import ResourceBudgetManager
from jarvis_lite.voice.tts import SpeechSynthesisService


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Test normalized pronunciation synthesis/playback.")
    parser.add_argument("--text", required=True, help="Original assistant response text.")
    parser.add_argument("--language", default="hinglish", help="en, en-us, hi, hinglish, or auto.")
    parser.add_argument("--strategy", default="", help="hindi_dominant, english_dominant, mixed_phonemes, or segmented.")
    parser.add_argument("--provider", default="", help="Override TTS provider (auto, kokoro_onnx, windows_sapi, text_only).")
    parser.add_argument("--synthesize-only", action="store_true", help="Do not play audio (default).")
    parser.add_argument("--play", action="store_true", help="Explicitly play audio on output device.")
    parser.add_argument("--json", action="store_true", help="Emit safe JSON output.")
    args = parser.parse_args(argv)

    root = resolve_project_root()
    overrides: dict[str, object] = {"voice": {"tts": {"enabled": True}}}
    if args.provider:
        overrides = {"voice": {"tts": {"enabled": True, "provider": args.provider}}}
    cfg = ConfigurationManager(project_root=root).load(runtime_overrides=overrides).config
    budget = ResourceBudgetManager(cfg.performance, target_dir=root)
    svc = SpeechSynthesisService(config=cfg, project_root=root, budget_manager=budget)
    try:
        plan = svc.normalizer.build_speech_plan(
            args.text,
            language=args.language,
            strategy_override=args.strategy,
            provider_id=(args.provider or "kokoro_onnx"),
            validate_phonemes=False,
        )
        res = svc.speak_text(
            args.text,
            language=args.language,
            strategy=args.strategy,
            play=bool(args.play and not args.synthesize_only),
        )
        payload = {
            "normalization": plan.normalization_result.to_safe_dict(include_text=True),
            "synthesis": res.to_safe_dict(),
        }
        if args.json:
            print(json.dumps(payload, ensure_ascii=False, indent=2))
        else:
            print(f"Speech-Ready: {plan.speech_ready_text}")
            print(
                f"Result      : status={res.status.value} | provider={res.provider_id} | "
                f"voice={res.voice_id} | strategy={res.normalization_strategy} | "
                f"segments={res.segment_count} | audio_ms={res.audio_duration_ms:.1f} | synth_ms={res.synthesis_duration_ms:.1f}"
            )
        return 0 if res.status.value in {"SYNTHESIZED", "PLAYBACK_COMPLETED"} else 1
    finally:
        svc.shutdown()


if __name__ == "__main__":
    sys.exit(main())
