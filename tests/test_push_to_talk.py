"""Unit tests for PushToTalkController debounce, release, focus-loss, and cancel."""

from __future__ import annotations

import unittest
from dataclasses import replace
from pathlib import Path

from niko.config.defaults import get_default_config_dict
from niko.config.loader import build_config_from_dict
from niko.tools.contracts import TrustedInputSource
from niko.voice.backend import FakeAudioBackend
from niko.voice.capture import VoiceCaptureManager
from niko.voice.push_to_talk import PushToTalkController
from tests.fixtures.audio.fixture_builder import generate_sine_pcm


def _enabled_config():
    cfg = build_config_from_dict(get_default_config_dict())
    return replace(cfg, voice=replace(cfg.voice, capture=replace(cfg.voice.capture, enabled=True)))


class TestPushToTalk(unittest.TestCase):
    def test_duplicate_press_events_ignored_while_held(self) -> None:
        pcm = generate_sine_pcm(sample_rate=16000, duration_seconds=0.5, channels=1)
        fake = FakeAudioBackend(auto_push_chunks=[(pcm, False)])
        mgr = VoiceCaptureManager(config=_enabled_config(), project_root=Path("."), backend=fake)
        ptt = PushToTalkController(mgr)
        try:
            first = ptt.press(input_source=TrustedInputSource.DESKTOP_GUI)
            second = ptt.press(input_source=TrustedInputSource.DESKTOP_GUI)
            self.assertIsNotNone(first)
            self.assertIsNone(second)
            self.assertEqual(fake.start_calls, 1)

            res = ptt.release()
            self.assertIsNotNone(res)
            assert res is not None
            self.assertTrue(res.success)
            self.assertFalse(ptt.is_pressed)
        finally:
            mgr.shutdown()

    def test_focus_loss_stops_active_capture_cleanly(self) -> None:
        pcm = generate_sine_pcm(sample_rate=16000, duration_seconds=0.4, channels=1)
        fake = FakeAudioBackend(auto_push_chunks=[(pcm, False)])
        mgr = VoiceCaptureManager(config=_enabled_config(), project_root=Path("."), backend=fake)
        ptt = PushToTalkController(mgr)
        try:
            ptt.press(input_source=TrustedInputSource.DESKTOP_GUI)
            res = ptt.on_focus_lost()
            self.assertIsNotNone(res)
            assert res is not None
            self.assertTrue(res.success)
            self.assertFalse(ptt.is_pressed)
            self.assertFalse(mgr.is_recording)
        finally:
            mgr.shutdown()


if __name__ == "__main__":
    unittest.main()
