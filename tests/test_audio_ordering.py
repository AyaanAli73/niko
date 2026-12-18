"""Tests for Part 7.4 sentence chunk sequence ordering, completion counts, and SAPI fallback."""

from __future__ import annotations

from pathlib import Path

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.core.resource_budget import ResourceBudgetManager
from jarvis_lite.voice.playback.models import SpeechLifecycleState
from jarvis_lite.voice.speaker import SpeakerController
from jarvis_lite.voice.synthesis import SpeechResult, SpeechWaveform, TtsSynthesisStatus
from jarvis_lite.voice.tts import SpeechSynthesisService


def _fake_waveform(sample_rate: int = 24000) -> SpeechWaveform:
    return SpeechWaveform(
        sample_rate=sample_rate,
        channels=1,
        frame_count=600,
        duration_ms=25.0,
        peak_abs=0.1,
        clipped_samples=0,
        pcm16_bytes=b"\x01\x00" * 600,
    )


def test_chunks_play_in_strict_sequence_order(tmp_path: Path) -> None:
    root = Path(__file__).resolve().parents[1]
    cfg = ConfigurationManager(project_root=root).load(
        runtime_overrides={"voice": {"tts": {"enabled": True}}}
    ).config
    budget = ResourceBudgetManager(cfg.performance, target_dir=tmp_path)
    played_chunks: list[int] = []

    class _FakeSpeaker(SpeakerController):
        def play_waveform(self, waveform, *, cancel_token=None):
            played_chunks.append(waveform.frame_count)
            return (True, 25.0)

    svc = SpeechSynthesisService(
        config=cfg,
        project_root=root,
        budget_manager=budget,
        speaker=_FakeSpeaker(config=cfg),
    )
    synth_texts: list[str] = []
    wf = _fake_waveform()

    def _synth(req):
        synth_texts.append(req.text)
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
        res = svc.speak_async("First sentence. Second sentence. Third sentence.", play=True).result(timeout=5.0)
        assert res.status == SpeechLifecycleState.COMPLETED
        assert res.total_chunks == 3
        assert res.completed_chunks == 3
        assert len(played_chunks) == 3
        assert synth_texts == ["First sentence.", "Second sentence.", "Third sentence."]
    finally:
        svc.shutdown()


def test_sapi_fallback_does_not_duplicate_playback(tmp_path: Path) -> None:
    root = Path(__file__).resolve().parents[1]
    cfg = ConfigurationManager(project_root=root).load(
        runtime_overrides={"voice": {"tts": {"enabled": True}}}
    ).config
    budget = ResourceBudgetManager(cfg.performance, target_dir=tmp_path)
    play_calls = 0

    class _CountingSpeaker(SpeakerController):
        def play_waveform(self, waveform, *, cancel_token=None):
            nonlocal play_calls
            play_calls += 1
            return (True, 25.0)

    svc = SpeechSynthesisService(
        config=cfg,
        project_root=root,
        budget_manager=budget,
        speaker=_CountingSpeaker(config=cfg),
    )
    wf = _fake_waveform(22050)
    svc._scheduler._synthesizer_fn = lambda req: SpeechResult(  # type: ignore[assignment]
        request_id=req.request_id,
        provider_id="windows_sapi",
        model_id="sapi",
        voice_id="Microsoft David Desktop",
        language=req.requested_language,
        status=TtsSynthesisStatus.SYNTHESIZED,
        sample_rate=22050,
        channels=1,
        audio_frame_count=600,
        audio_duration_ms=25.0,
        waveform=wf,
    )
    try:
        res = svc.speak_async("One sentence.", play=True).result(timeout=5.0)
        assert res.status == SpeechLifecycleState.COMPLETED
        assert res.actual_provider == "windows_sapi"
        assert play_calls == 1
    finally:
        svc.shutdown()
