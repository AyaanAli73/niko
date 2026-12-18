"""Tests for Part 7.4 stale speech rejection (generation bump, expired confirmation, late audio)."""

from __future__ import annotations

import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.core.resource_budget import ResourceBudgetManager
from jarvis_lite.voice.playback.models import SpeechLifecycleState
from jarvis_lite.voice.speaker import SpeakerController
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


def test_expired_confirmation_and_generation_bump_never_synthesize_or_play(tmp_path: Path) -> None:
    root = Path(__file__).resolve().parents[1]
    cfg = ConfigurationManager(project_root=root).load(
        runtime_overrides={"voice": {"tts": {"enabled": True}}}
    ).config
    budget = ResourceBudgetManager(cfg.performance, target_dir=tmp_path)
    played = 0

    class _CountingSpeaker(SpeakerController):
        def play_waveform(self, waveform, *, cancel_token=None):
            nonlocal played
            played += 1
            return (True, 25.0)

    svc = SpeechSynthesisService(
        config=cfg,
        project_root=root,
        budget_manager=budget,
        speaker=_CountingSpeaker(config=cfg),
    )
    synth_calls = 0
    wf = _fake_waveform()

    def _synth(req):
        nonlocal synth_calls
        synth_calls += 1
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
    try:
        past = (datetime.now(timezone.utc) - timedelta(seconds=10)).isoformat(timespec="seconds")
        res_exp = svc.speak_async("Please confirm deletion.", expires_at=past, play=True).result(timeout=5.0)
        assert res_exp.status == SpeechLifecycleState.CANCELLED
        assert played == 0
        assert synth_calls == 0

        # Late native synthesis discarded after generation bump / stop
        started = threading.Event()
        release = threading.Event()

        def _slow_synth(req):
            started.set()
            release.wait(timeout=2.0)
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

        svc._scheduler._synthesizer_fn = _slow_synth  # type: ignore[assignment]
        fut = svc.speak_async("Late response.", play=True)
        assert started.wait(timeout=2.0)
        svc.scheduler.bump_generation()
        release.set()
        res_late = fut.result(timeout=5.0)
        assert res_late.status == SpeechLifecycleState.CANCELLED
        assert played == 0
    finally:
        svc.shutdown()
