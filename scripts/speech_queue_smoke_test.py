"""Smoke test for Part 7.4 async sentence-chunked speech scheduling (synthetic & real provider)."""

from __future__ import annotations

import argparse
import json
import sys

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.config.paths import resolve_project_root
from jarvis_lite.core.resource_budget import ResourceBudgetManager
from jarvis_lite.voice.synthesis import SpeechResult, SpeechWaveform, TtsSynthesisStatus
from jarvis_lite.voice.tts import SpeechSynthesisService


def _fake_waveform(duration_ms: int = 80, sample_rate: int = 24000) -> SpeechWaveform:
    frames = max(1, int(sample_rate * duration_ms / 1000))
    return SpeechWaveform(
        sample_rate=sample_rate,
        channels=1,
        frame_count=frames,
        duration_ms=float(duration_ms),
        peak_abs=0.1,
        clipped_samples=0,
        pcm16_bytes=b"\x01\x00" * frames,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Smoke test Part 7.4 async speech scheduling.")
    parser.add_argument("--synthetic", action="store_true")
    parser.add_argument("--real-provider", action="store_true")
    parser.add_argument("--text", default="Opening Chrome now. First result is ready. Let me know if you need anything else.")
    parser.add_argument("--language", default="en-gb")
    parser.add_argument("--play", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    if not args.synthetic and not args.real_provider:
        args.synthetic = True

    root = resolve_project_root()
    results: dict[str, object] = {}

    if args.synthetic:
        cfg = ConfigurationManager(project_root=root).load(
            runtime_overrides={"voice": {"tts": {"enabled": True}}}
        ).config
        budget = ResourceBudgetManager(cfg.performance, target_dir=root)
        svc = SpeechSynthesisService(config=cfg, project_root=root, budget_manager=budget)
        wf = _fake_waveform(60)
        svc._scheduler._synthesizer_fn = lambda req: SpeechResult(  # type: ignore[assignment]
            request_id=req.request_id,
            provider_id="synthetic_smoke",
            model_id="synthetic",
            voice_id=req.voice_id or "bm_george",
            language=req.requested_language,
            status=TtsSynthesisStatus.SYNTHESIZED,
            sample_rate=24000,
            channels=1,
            audio_frame_count=wf.frame_count,
            audio_duration_ms=60.0,
            synthesis_duration_ms=1.0,
            waveform=wf,
        )
        try:
            res = svc.speak_async(args.text, language=args.language, play=False).result(timeout=10.0)
            results["synthetic"] = {
                "status": res.status.value,
                "total_chunks": res.total_chunks,
                "completed_chunks": res.completed_chunks,
                "first_audio_ms": round(res.first_audio_ms or 0.0, 2),
                "elapsed_ms": round(res.elapsed_ms, 2),
            }
        finally:
            svc.shutdown()

    if args.real_provider:
        cfg = ConfigurationManager(project_root=root).load(
            runtime_overrides={"voice": {"tts": {"enabled": True}}}
        ).config
        budget = ResourceBudgetManager(cfg.performance, target_dir=root)
        svc = SpeechSynthesisService(config=cfg, project_root=root, budget_manager=budget)
        try:
            res = svc.speak_async(args.text, language=args.language, play=bool(args.play)).result(timeout=30.0)
            results["real_provider"] = {
                "status": res.status.value,
                "provider_id": res.actual_provider,
                "total_chunks": res.total_chunks,
                "completed_chunks": res.completed_chunks,
                "first_audio_ms": round(res.first_audio_ms or 0.0, 2),
                "elapsed_ms": round(res.elapsed_ms, 2),
                "played": bool(args.play),
                "error_code": res.error_code,
            }
        finally:
            svc.shutdown()

    if args.json:
        print(json.dumps(results, indent=2))
    else:
        print("JARVIS Lite — Speech Queue Smoke Test (Part 7.4)")
        for mode, data in results.items():
            print(f"  {mode}: {data}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
