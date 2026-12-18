"""Smoke test for Part 7.4 mid-speech cancellation and half-duplex PTT interruption."""

from __future__ import annotations

import argparse
import json
import sys
import threading
import time

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.config.paths import resolve_project_root
from jarvis_lite.core.resource_budget import ResourceBudgetManager
from jarvis_lite.voice.synthesis import SpeechResult, SpeechWaveform, TtsSynthesisStatus
from jarvis_lite.voice.tts import SpeechSynthesisService


def _fake_waveform(duration_ms: int = 200, sample_rate: int = 24000) -> SpeechWaveform:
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
    parser = argparse.ArgumentParser(description="Test Part 7.4 speech interruption.")
    parser.add_argument("--synthetic", action="store_true")
    parser.add_argument("--real-provider", action="store_true")
    parser.add_argument("--play", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    if not args.synthetic and not args.real_provider:
        args.synthetic = True

    root = resolve_project_root()
    payload: dict[str, object] = {}

    if args.synthetic:
        cfg = ConfigurationManager(project_root=root).load(
            runtime_overrides={"voice": {"tts": {"enabled": True}}}
        ).config
        budget = ResourceBudgetManager(cfg.performance, target_dir=root)
        svc = SpeechSynthesisService(config=cfg, project_root=root, budget_manager=budget)
        started = threading.Event()
        wf = _fake_waveform(200)

        def _synth(req):
            started.set()
            time.sleep(0.06)
            return SpeechResult(
                request_id=req.request_id,
                provider_id="synthetic_interrupt",
                model_id="synthetic",
                voice_id="bm_george",
                language=req.requested_language,
                status=TtsSynthesisStatus.SYNTHESIZED,
                sample_rate=24000,
                channels=1,
                audio_frame_count=wf.frame_count,
                audio_duration_ms=200.0,
                synthesis_duration_ms=5.0,
                waveform=wf,
            )

        svc._scheduler._synthesizer_fn = _synth  # type: ignore[assignment]
        try:
            fut = svc.speak_async(
                "Sentence one starts here. Sentence two continues. Sentence three finishes.",
                language="en-gb",
                play=False,
            )
            started.wait(timeout=2.0)
            stop_info = svc.stop_speaking(reason="manual_stop_test")
            res = fut.result(timeout=5.0)
            payload["synthetic"] = {
                "cancellation_status": res.cancellation_status,
                "completed_chunks": res.completed_chunks,
                "total_chunks": res.total_chunks,
                "stop_info": stop_info,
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
            fut = svc.speak_async(
                "Good morning, sir. Opening Google Chrome now. Searching for Python documentation.",
                language="en-gb",
                play=bool(args.play),
            )
            time.sleep(0.05)
            stop_info = svc.stop_speaking(reason="real_provider_stop_test")
            res = fut.result(timeout=15.0)
            payload["real_provider"] = {
                "cancellation_status": res.cancellation_status,
                "completed_chunks": res.completed_chunks,
                "total_chunks": res.total_chunks,
                "stop_info": stop_info,
            }
        finally:
            svc.shutdown()

    if args.json:
        print(json.dumps(payload, indent=2))
    else:
        print("JARVIS Lite — Speech Interruption Test (Part 7.4)")
        for key, data in payload.items():
            print(f"  {key}: {data}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
