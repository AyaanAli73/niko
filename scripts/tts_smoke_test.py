"""Controlled offline TTS synthesis & explicit playback smoke test."""

from __future__ import annotations

import argparse
import json
import sys

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.config.paths import resolve_project_root
from jarvis_lite.core.resource_budget import ResourceBudgetManager
from jarvis_lite.voice.tts import SpeechSynthesisService


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Smoke-test offline TTS synthesis/playback cleanly.")
    parser.add_argument("--text", default="Good morning, sir.", help="Plain text to synthesize.")
    parser.add_argument("--language", default="en-gb", help="en-gb, en-us, or hi-in.")
    parser.add_argument("--provider", default="", help="Override TTS provider mode (auto, kokoro_onnx, windows_sapi, text_only).")
    parser.add_argument("--voice", default="", help="Explicit preset_id or voice_id.")
    parser.add_argument("--speed", type=float, default=1.0, help="Synthesis speed multiplier (0.5..2.0).")
    parser.add_argument("--synthesize-only", action="store_true", help="Synthesize into memory without audio playback (default).")
    parser.add_argument("--play", action="store_true", help="Explicitly play synthesized audio on local output device.")
    parser.add_argument("--save-wav", default="", help="Explicit filename inside data/voice/tts/ when WAV export is enabled.")
    parser.add_argument("--json", action="store_true", help="Emit safe JSON diagnostics.")
    args = parser.parse_args(argv)

    root = resolve_project_root()
    overrides: dict[str, object] = {"voice": {"tts": {"enabled": True}}}
    if args.provider:
        overrides = {"voice": {"tts": {"enabled": True, "provider": args.provider}}}
    if args.save_wav:
        overrides["voice"]["tts"]["playback"] = {"allow_explicit_wav_export": True}  # type: ignore[index]

    cfg = ConfigurationManager(project_root=root).load(runtime_overrides=overrides).config
    budget = ResourceBudgetManager(cfg.performance, target_dir=root)
    svc = SpeechSynthesisService(config=cfg, project_root=root, budget_manager=budget)
    try:
        res = svc.speak_text(
            args.text,
            language=args.language,
            voice_id=args.voice,
            speed=args.speed,
            play=bool(args.play and not args.synthesize_only),
            explicit_wav_export_path=args.save_wav or None,
        )
        if args.json:
            print(json.dumps(res.to_safe_dict(), indent=2))
        else:
            print(
                f"TTS Smoke: status={res.status.value} | provider={res.provider_id} | "
                f"voice={res.voice_id} | audio_ms={res.audio_duration_ms:.1f} | "
                f"synth_ms={res.synthesis_duration_ms:.1f} | fallback={res.fallback_used} | {res.message}"
            )
        return 0 if res.status.value in {"SYNTHESIZED", "PLAYBACK_COMPLETED"} else 1
    finally:
        svc.shutdown()


if __name__ == "__main__":
    sys.exit(main())
