"""Tests for Part 7.4 mid-speech cancellation, silent stop, and playback error handling."""

from __future__ import annotations

import threading
from pathlib import Path

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.core.resource_budget import ResourceBudgetManager
from jarvis_lite.voice.playback.models import InterruptionOutcome, SpeechLifecycleState
from jarvis_lite.voice.speaker import SpeakerController
from jarvis_lite.voice.synthesis import SpeechResult, SpeechWaveform, TtsSynthesisStatus
from jarvis_lite.voice.synthesis.errors import TtsError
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


def test_stop_speaking_mid_utterance_and_no_audio_ack(tmp_path: Path) -> None:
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

    svc._scheduler._synthesizer_fn = _synth  # type: ignore[assignment]
    try:
        fut = svc.speak_async("Chunk one. Chunk two. Chunk three.", play=False)
        assert entered.wait(timeout=2.0)
        stop_info = svc.stop_speaking(reason="user_stop")
        release.set()
        res = fut.result(timeout=5.0)
        assert res.status == SpeechLifecycleState.CANCELLED
        assert res.cancellation_status in {
            InterruptionOutcome.PLAYBACK_STOPPED.value,
            InterruptionOutcome.SYNTHESIS_CANCELLED.value,
        }
        assert stop_info["cancelled_jobs"] >= 1
        assert cfg.voice.tts.interruption.stop_acknowledgement_audio is False
    finally:
        release.set()
        svc.shutdown()


def test_playback_device_error_reports_failed_cleanly(tmp_path: Path) -> None:
    root = Path(__file__).resolve().parents[1]
    cfg = ConfigurationManager(project_root=root).load(
        runtime_overrides={"voice": {"tts": {"enabled": True}}}
    ).config
    budget = ResourceBudgetManager(cfg.performance, target_dir=tmp_path)

    class _FailingSpeaker(SpeakerController):
        def play_waveform(self, waveform, *, cancel_token=None):
            raise TtsError("TTS_PLAYBACK_FAILED", "No audio output device.")

    svc = SpeechSynthesisService(
        config=cfg,
        project_root=root,
        budget_manager=budget,
        speaker=_FailingSpeaker(config=cfg),
    )
    wf = _fake_waveform()
    svc._scheduler._synthesizer_fn = lambda req: SpeechResult(  # type: ignore[assignment]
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
    try:
        res = svc.speak_async("Short notice.", play=True).result(timeout=5.0)
        assert res.status == SpeechLifecycleState.FAILED
        assert res.error_code == "TTS_PLAYBACK_FAILED"
    finally:
        svc.shutdown()
