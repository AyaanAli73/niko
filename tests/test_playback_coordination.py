"""Tests for Part 7.4 half-duplex microphone, wake-word, and PTT coordination."""

from __future__ import annotations

from pathlib import Path

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.config.schema import VoiceAudioCoordinationConfig
from jarvis_lite.core.resource_budget import ResourceBudgetManager
from jarvis_lite.tools.contracts import TrustedInputSource
from jarvis_lite.voice.playback.microphone_coordinator import MicrophoneCoordinator
from jarvis_lite.voice.speaker import SpeakerController
from jarvis_lite.voice.synthesis import SpeechResult, SpeechWaveform, TtsSynthesisStatus
from jarvis_lite.voice.tts import SpeechSynthesisService


class _FakeWakeController:
    def __init__(self, initial_state: str = "ARMED") -> None:
        self.state = initial_state
        self.events: list[str] = []

    def get_status(self) -> dict[str, str]:
        return {"state": self.state}

    def suspend_wake_listening(self, *, reason: str = "") -> None:
        self.state = "SUSPENDED"
        self.events.append(f"suspend:{reason}")

    def resume_wake_listening(self, *, explicit_user_action: bool = False) -> None:
        self.state = "ARMED"
        self.events.append(f"resume:{explicit_user_action}")


class _FakeCaptureManager:
    def __init__(self) -> None:
        self.is_recording = False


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


def test_half_duplex_does_not_reopen_wake_between_chunks(tmp_path: Path) -> None:
    root = Path(__file__).resolve().parents[1]
    cfg = ConfigurationManager(project_root=root).load(
        runtime_overrides={
            "voice": {
                "tts": {"enabled": True},
                "audio_coordination": {"post_playback_cooldown_ms": 50},
            }
        }
    ).config
    budget = ResourceBudgetManager(cfg.performance, target_dir=tmp_path)
    wake = _FakeWakeController("ARMED")
    cap = _FakeCaptureManager()

    class _FakeSpeaker(SpeakerController):
        def play_waveform(self, waveform, *, cancel_token=None):
            assert wake.state == "SUSPENDED"
            return (True, 25.0)

    svc = SpeechSynthesisService(
        config=cfg,
        project_root=root,
        budget_manager=budget,
        speaker=_FakeSpeaker(config=cfg),
    )
    svc.attach_audio_controllers(wake_controller=wake, capture_manager=cap)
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
        res = svc.speak_async("First sentence. Second sentence.", play=True).result(timeout=5.0)
        assert res.completed_chunks == 2
        assert wake.events.count("suspend:assistant_playback") == 1
        assert wake.events.count("resume:False") == 1
    finally:
        svc.shutdown()


def test_emergency_stop_and_user_disable_prevent_auto_resume() -> None:
    wake = _FakeWakeController("ARMED")
    coord = MicrophoneCoordinator(
        config=VoiceAudioCoordinationConfig(post_playback_cooldown_ms=0),
        wake_controller=wake,
    )
    coord.prepare_for_playback()
    coord.mark_emergency_stop(True)
    coord.finish_playback(apply_cooldown=False)
    assert wake.state == "SUSPENDED"

    wake2 = _FakeWakeController("ARMED")
    coord2 = MicrophoneCoordinator(
        config=VoiceAudioCoordinationConfig(post_playback_cooldown_ms=0),
        wake_controller=wake2,
    )
    coord2.prepare_for_playback()
    coord2.mark_user_disabled_listening(True)
    coord2.finish_playback(apply_cooldown=False)
    assert wake2.state == "SUSPENDED"


def test_ptt_interrupt_stops_playback_before_starting_capture() -> None:
    events: list[str] = []

    class _Ptt:
        def press(self, *, input_source):
            events.append(f"ptt_press:{input_source.value}")
            return {"accepted": True}

    coord = MicrophoneCoordinator(config=VoiceAudioCoordinationConfig(post_playback_cooldown_ms=0))
    outcome = coord.handle_push_to_talk_interrupt(
        ptt_controller=_Ptt(),
        stop_playback_fn=lambda: (events.append("stop_playback"), {"stopped": True})[1],
        is_still_pressed_fn=lambda: True,
        input_source=TrustedInputSource.DESKTOP_GUI,
    )
    assert outcome["recording_started"] is True
    assert outcome["reason"] == "started"
    assert events == ["stop_playback", "ptt_press:DESKTOP_GUI"]
