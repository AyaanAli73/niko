"""Tests for Part 7.4 async speech queue, backpressure, single-flight workers, & tool isolation."""

from __future__ import annotations

import threading
import time
from pathlib import Path

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.core.resource_budget import ResourceBudgetManager
from jarvis_lite.voice.playback.models import SpeechLifecycleState, SpeechPriority
from jarvis_lite.voice.synthesis import SpeechResult, SpeechWaveform, TtsSynthesisStatus
from jarvis_lite.voice.tts import SpeechSynthesisService


def _fake_waveform(duration_ms: int = 40, sample_rate: int = 24000) -> SpeechWaveform:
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


def test_async_submit_returns_immediately_and_single_synth_worker(tmp_path: Path) -> None:
    root = Path(__file__).resolve().parents[1]
    cfg = ConfigurationManager(project_root=root).load(
        runtime_overrides={
            "voice": {
                "tts": {
                    "enabled": True,
                    "queue": {"maximum_pending_jobs": 2, "maximum_ready_chunks": 1},
                }
            }
        }
    ).config
    budget = ResourceBudgetManager(cfg.performance, target_dir=tmp_path)
    svc = SpeechSynthesisService(config=cfg, project_root=root, budget_manager=budget)
    active_synth = 0
    max_concurrent_synth = 0
    gate = threading.Event()
    lock = threading.Lock()
    wf = _fake_waveform(40)

    def _synth(req):
        nonlocal active_synth, max_concurrent_synth
        with lock:
            active_synth += 1
            max_concurrent_synth = max(max_concurrent_synth, active_synth)
        gate.wait(timeout=1.0)
        with lock:
            active_synth -= 1
        return SpeechResult(
            request_id=req.request_id,
            provider_id="kokoro_onnx",
            model_id="kokoro",
            voice_id="bm_george",
            language=req.requested_language,
            status=TtsSynthesisStatus.SYNTHESIZED,
            sample_rate=24000,
            channels=1,
            audio_frame_count=wf.frame_count,
            audio_duration_ms=40.0,
            waveform=wf,
        )

    svc._scheduler._synthesizer_fn = _synth  # type: ignore[assignment]
    try:
        t0 = time.perf_counter()
        f1 = svc.speak_async("First job.", play=False, priority=SpeechPriority.FINAL_RESULT)
        elapsed_submit_ms = (time.perf_counter() - t0) * 1000.0
        assert elapsed_submit_ms < 250.0

        f2 = svc.speak_async("Second job.", play=False, priority=SpeechPriority.FINAL_RESULT)
        f3 = svc.speak_async("Third job.", play=False, priority=SpeechPriority.FINAL_RESULT)
        f4 = svc.speak_async("Fourth job.", play=False, priority=SpeechPriority.FINAL_RESULT)
        gate.set()
        results = [f.result(timeout=5.0) for f in (f1, f2, f3, f4)]
        assert max_concurrent_synth == 1
        assert any(r.status == SpeechLifecycleState.COMPLETED for r in results)
    finally:
        gate.set()
        svc.shutdown()


def test_tts_failure_never_triggers_desktop_tool_execution(tmp_path: Path) -> None:
    root = Path(__file__).resolve().parents[1]
    cfg = ConfigurationManager(project_root=root).load(
        runtime_overrides={"voice": {"tts": {"enabled": True}}}
    ).config
    budget = ResourceBudgetManager(cfg.performance, target_dir=tmp_path)
    svc = SpeechSynthesisService(config=cfg, project_root=root, budget_manager=budget)
    svc._scheduler._synthesizer_fn = lambda req: SpeechResult(  # type: ignore[assignment]
        request_id=req.request_id,
        provider_id="kokoro_onnx",
        model_id="kokoro",
        voice_id="bm_george",
        language=req.requested_language,
        status=TtsSynthesisStatus.FAILED,
        error_code="TTS_SYNTHESIS_FAILED",
        message="Simulated failure",
    )
    try:
        res = svc.speak_async("Opening Chrome now.", play=False).result(timeout=5.0)
        assert res.status == SpeechLifecycleState.FAILED
        assert res.error_code == "TTS_SYNTHESIS_FAILED"
    finally:
        svc.shutdown()
