"""Unit tests for voice capture lifecycle state machine and clean resource cleanup."""

from __future__ import annotations

import unittest
from dataclasses import replace
from pathlib import Path

from jarvis_lite.config.defaults import get_default_config_dict
from jarvis_lite.config.loader import build_config_from_dict
from jarvis_lite.voice.backend import FakeAudioBackend
from jarvis_lite.voice.capture import VoiceCaptureManager
from jarvis_lite.voice.errors import VoiceCaptureError
from jarvis_lite.voice.lifecycle import validate_transition
from jarvis_lite.voice.models import CaptureLifecycleState
from tests.fixtures.audio.fixture_builder import generate_sine_pcm


def _enabled_config():
    cfg = build_config_from_dict(get_default_config_dict())
    return replace(cfg, voice=replace(cfg.voice, capture=replace(cfg.voice.capture, enabled=True)))


class TestCaptureLifecycle(unittest.TestCase):
    def test_invalid_state_transitions_rejected(self) -> None:
        for src, dst in (
            (CaptureLifecycleState.IDLE, CaptureLifecycleState.STOPPING),
            (CaptureLifecycleState.CLOSED, CaptureLifecycleState.STARTING),
            (CaptureLifecycleState.STARTING, CaptureLifecycleState.FINALIZING),
        ):
            with self.assertRaises(VoiceCaptureError) as ctx:
                validate_transition(src, dst)
            self.assertEqual(ctx.exception.error_code, "CAPTURE_INVALID_STATE")

    def test_stream_open_failure_closes_and_discards_without_leak(self) -> None:
        fake = FakeAudioBackend(
            fail_on_open_error=VoiceCaptureError(
                "AUDIO_STREAM_START_FAILED", "Simulated driver failure."
            )
        )
        mgr = VoiceCaptureManager(config=_enabled_config(), project_root=Path("."), backend=fake)
        with self.assertRaises(VoiceCaptureError):
            mgr.start_capture()
        self.assertFalse(mgr.is_recording)
        self.assertEqual(mgr.lifecycle_state, CaptureLifecycleState.FAILED)
        mgr.shutdown()

    def test_shutdown_stops_active_stream_and_discards_audio(self) -> None:
        pcm = generate_sine_pcm(sample_rate=16000, duration_seconds=0.5, channels=1)
        fake = FakeAudioBackend(auto_push_chunks=[(pcm, False)])
        mgr = VoiceCaptureManager(config=_enabled_config(), project_root=Path("."), backend=fake)
        mgr.start_capture()
        self.assertTrue(mgr.is_recording)
        mgr.shutdown()
        self.assertFalse(mgr.is_recording)
        self.assertEqual(mgr.lifecycle_state, CaptureLifecycleState.CLOSED)
        self.assertEqual(fake.close_calls, 1)


if __name__ == "__main__":
    unittest.main()
