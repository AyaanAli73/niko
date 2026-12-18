"""Unit tests for cooperative cancellation, emergency abort, and buffer discard."""

from __future__ import annotations

import threading
import unittest
from dataclasses import replace
from pathlib import Path

from jarvis_lite.config.defaults import get_default_config_dict
from jarvis_lite.config.loader import build_config_from_dict
from jarvis_lite.voice.backend import FakeAudioBackend
from jarvis_lite.voice.capture import VoiceCaptureManager
from jarvis_lite.voice.errors import VoiceCaptureError
from jarvis_lite.voice.models import CaptureLifecycleState, CaptureRequest
from tests.fixtures.audio.fixture_builder import generate_sine_pcm


def _enabled_config():
    cfg = build_config_from_dict(get_default_config_dict())
    return replace(cfg, voice=replace(cfg.voice, capture=replace(cfg.voice.capture, enabled=True)))


class TestAudioCancellation(unittest.TestCase):
    def test_pre_cancelled_token_blocks_stream_startup(self) -> None:
        fake = FakeAudioBackend()
        mgr = VoiceCaptureManager(config=_enabled_config(), project_root=Path("."), backend=fake)
        tok = threading.Event()
        tok.set()
        try:
            with self.assertRaises(VoiceCaptureError) as ctx:
                mgr.start_capture(CaptureRequest(cancel_token=tok))
            self.assertEqual(ctx.exception.error_code, "CAPTURE_CANCELLED")
            self.assertEqual(fake.start_calls, 0)
        finally:
            mgr.shutdown()

    def test_cancel_during_recording_aborts_stream_and_wipes_pcm(self) -> None:
        pcm = generate_sine_pcm(sample_rate=16000, duration_seconds=0.5, channels=1)
        fake = FakeAudioBackend(auto_push_chunks=[(pcm, False)])
        mgr = VoiceCaptureManager(config=_enabled_config(), project_root=Path("."), backend=fake)
        tok = threading.Event()
        try:
            mgr.start_capture(CaptureRequest(cancel_token=tok))
            tok.set()
            res = mgr.cancel_capture()
            self.assertIsNotNone(res)
            assert res is not None
            self.assertTrue(res.cancelled)
            self.assertEqual(res.state, CaptureLifecycleState.CANCELLED)
            self.assertEqual(len(res.pcm_bytes), 0)
            self.assertFalse(mgr.is_recording)
            self.assertEqual(fake.close_calls, 1)
        finally:
            mgr.shutdown()


if __name__ == "__main__":
    unittest.main()
