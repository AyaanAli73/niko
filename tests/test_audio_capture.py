"""Unit tests for VoiceCaptureManager recording workflows, errors, and normalization."""

from __future__ import annotations

import unittest
from dataclasses import replace
from pathlib import Path

from jarvis_lite.config.defaults import get_default_config_dict
from jarvis_lite.config.loader import build_config_from_dict
from jarvis_lite.voice.backend import FakeAudioBackend, RawAudioDeviceRecord
from jarvis_lite.voice.capture import VoiceCaptureManager
from jarvis_lite.voice.errors import VoiceCaptureError
from jarvis_lite.voice.models import TARGET_CAPTURE_FORMAT, CaptureLifecycleState, CaptureRequest
from tests.fixtures.audio.fixture_builder import generate_sine_pcm


def _enabled_config():
    cfg = build_config_from_dict(get_default_config_dict())
    return replace(cfg, voice=replace(cfg.voice, capture=replace(cfg.voice.capture, enabled=True)))


class TestAudioCapture(unittest.TestCase):
    def test_end_to_end_synthetic_48k_stereo_capture_normalizes_to_16k_mono(self) -> None:
        pcm = generate_sine_pcm(sample_rate=48000, duration_seconds=0.5, freq_hz=440.0, channels=2)
        fake = FakeAudioBackend(
            devices=[RawAudioDeviceRecord(0, "Realtek 48k Mic", "Windows WASAPI", 2, 0, 48000.0)],
            supported_formats={0: {(48000, 2)}},
            auto_push_chunks=[(pcm, False)],
        )
        mgr = VoiceCaptureManager(config=_enabled_config(), project_root=Path("."), backend=fake)
        try:
            mgr.start_capture(CaptureRequest(trigger_mode="push_to_talk"))
            res = mgr.stop_capture()
            self.assertTrue(res.success)
            self.assertEqual(res.state, CaptureLifecycleState.READY)
            self.assertEqual(res.normalized_format, TARGET_CAPTURE_FORMAT)
            self.assertTrue(res.normalization_applied)
            self.assertAlmostEqual(res.duration_seconds, 0.5, delta=0.05)
            self.assertIsNotNone(res.metrics)
            assert res.metrics is not None
            self.assertFalse(res.metrics.is_silence)
            self.assertNotIn("pcm_bytes", res.to_safe_dict())
        finally:
            mgr.shutdown()

    def test_empty_capture_and_too_short_capture_reported_cleanly(self) -> None:
        fake_empty = FakeAudioBackend()
        mgr = VoiceCaptureManager(
            config=_enabled_config(), project_root=Path("."), backend=fake_empty
        )
        try:
            mgr.start_capture()
            res = mgr.stop_capture()
            self.assertFalse(res.success)
            self.assertEqual(res.error_code, "CAPTURE_EMPTY")
        finally:
            mgr.shutdown()

        short_pcm = generate_sine_pcm(sample_rate=16000, duration_seconds=0.05, channels=1)
        fake_short = FakeAudioBackend(auto_push_chunks=[(short_pcm, False)])
        mgr_short = VoiceCaptureManager(
            config=_enabled_config(), project_root=Path("."), backend=fake_short
        )
        try:
            mgr_short.start_capture()
            res_s = mgr_short.stop_capture()
            self.assertFalse(res_s.success)
            self.assertEqual(res_s.error_code, "CAPTURE_TOO_SHORT")
        finally:
            mgr_short.shutdown()

    def test_stream_overflow_fails_honestly_and_concurrent_session_blocked(self) -> None:
        pcm = generate_sine_pcm(sample_rate=16000, duration_seconds=0.4, channels=1)
        fake = FakeAudioBackend(auto_push_chunks=[(pcm, True)])
        mgr = VoiceCaptureManager(config=_enabled_config(), project_root=Path("."), backend=fake)
        try:
            mgr.start_capture()
            with self.assertRaises(VoiceCaptureError) as ctx:
                mgr.start_capture()
            self.assertEqual(ctx.exception.error_code, "CAPTURE_ALREADY_ACTIVE")
            res = mgr.stop_capture()
            self.assertFalse(res.success)
            self.assertEqual(res.error_code, "CAPTURE_BUFFER_OVERFLOW")
        finally:
            mgr.shutdown()


if __name__ == "__main__":
    unittest.main()
