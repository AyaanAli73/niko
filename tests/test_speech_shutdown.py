"""Tests for Part 7.4 clean scheduler shutdown, rejection after shutdown, & zero leaked threads."""

from __future__ import annotations

import threading
from pathlib import Path

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.core.resource_budget import ResourceBudgetManager
from jarvis_lite.voice.playback.models import SpeechLifecycleState
from jarvis_lite.voice.synthesis import SpeechResult, SpeechWaveform, TtsSynthesisStatus
from jarvis_lite.voice.tts import SpeechSynthesisService


def _fake_waveform() -> SpeechWaveform:
    return SpeechWaveform(
        sample_rate=24000,
        channels=1,
        frame_count=600,
        duration_ms=25.0,
        peak_abs=0.1,
        clipped_samples=0,
        pcm16_bytes=b"\x01\x00" * 600,
    )


def test_shutdown_stops_active_workers_and_rejects_new_jobs(tmp_path: Path) -> None:
    root = Path(__file__).resolve().parents[1]
    cfg = ConfigurationManager(project_root=root).load(
        runtime_overrides={"voice": {"tts": {"enabled": True}}}
    ).config
    budget = ResourceBudgetManager(cfg.performance, target_dir=tmp_path)
    svc = SpeechSynthesisService(config=cfg, project_root=root, budget_manager=budget)
    entered = threading.Event()
    release = threading.Event()
    wf = _fake_waveform()

    def _synth(req):
        entered.set()
        release.wait(timeout=1.5)
        return SpeechResult(
            request_id=req.request_id,
            provider_id="kokoro_onnx",
            model_id="kokoro",
            voice_id="bm_george",
            language=req.requested_language,
            status=TtsSynthesisStatus.SYNTHESIZED,
            sample_rate=24000,
            channels=1,
            audio_frame_count=600,
            audio_duration_ms=25.0,
            waveform=wf,
        )

    svc._scheduler._synthesizer_fn = _synth  # type: ignore[assignment]
    fut = svc.speak_async("Active speech during shutdown.", play=False)
    assert entered.wait(timeout=2.0)
    release.set()
    svc.shutdown()
    assert svc.scheduler._shutdown_flag is True
    assert svc.scheduler.get_status()["active_jobs"] == 0
    res = fut.result(timeout=5.0)
    assert res.status in {SpeechLifecycleState.CANCELLED, SpeechLifecycleState.COMPLETED}

    after = svc.speak_async("Submitted after shutdown.", play=False).result(timeout=5.0)
    assert after.status == SpeechLifecycleState.SHUTTING_DOWN

    live_names = [t.name for t in threading.enumerate() if t.is_alive()]
    assert not any(n.startswith("jarvis-tts-") for n in live_names)
