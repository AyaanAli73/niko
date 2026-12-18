"""Unit tests for cooperative cancellation during capture and VAD segmentation."""

from __future__ import annotations

import threading
import unittest
from dataclasses import replace
from pathlib import Path

from jarvis_lite.config.defaults import get_default_config_dict
from jarvis_lite.config.loader import build_config_from_dict
from jarvis_lite.voice.backend import FakeAudioBackend
from jarvis_lite.voice.capture import VoiceCaptureManager
from jarvis_lite.voice.models import CaptureRequest
from jarvis_lite.voice.vad import DetectorState, StopReason, VoiceActivityService
from tests.fixtures.audio.fixture_builder import build_vad_scenario, generate_sine_pcm


class TestVadCancellation(unittest.TestCase):
    def test_cancelled_token_invalidates_utterance_and_clears_pcm(self) -> None:
        cfg = build_config_from_dict(get_default_config_dict())
        svc = VoiceActivityService(cfg)
        tok = threading.Event()
        tok.set()
        res = svc.analyze_pcm(build_vad_scenario("clean_utterance_with_preroll").pcm_bytes, cancel_token=tok)
        self.assertEqual(res.status, DetectorState.CANCELLED)
        self.assertEqual(res.stop_reason, StopReason.USER_CANCELLED)
        self.assertFalse(res.usable_for_transcription)
        self.assertEqual(res.pcm_bytes, b"")

    def test_capture_manager_cancel_produces_no_usable_utterance(self) -> None:
        cfg = build_config_from_dict(get_default_config_dict())
        en_cfg = replace(cfg, voice=replace(cfg.voice, capture=replace(cfg.voice.capture, enabled=True)))
        fake = FakeAudioBackend(auto_push_chunks=[(generate_sine_pcm(duration_seconds=0.5), False)])
        mgr = VoiceCaptureManager(config=en_cfg, project_root=Path("."), backend=fake)
        tok = threading.Event()
        try:
            mgr.start_capture(CaptureRequest(cancel_token=tok))
            tok.set()
            res = mgr.cancel_capture()
            self.assertIsNotNone(res)
            assert res is not None
            self.assertTrue(res.cancelled)
            self.assertEqual(res.pcm_bytes, b"")
            self.assertIsNone(res.utterance)
        finally:
            mgr.shutdown()


if __name__ == "__main__":
    unittest.main()
