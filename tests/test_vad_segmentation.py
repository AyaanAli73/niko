"""Unit tests for conservative segmentation, truncation, uncertainty, and quality flags."""

from __future__ import annotations

import unittest

from jarvis_lite.config.defaults import get_default_config_dict
from jarvis_lite.config.loader import build_config_from_dict
from jarvis_lite.voice.vad import AudioQualityFlag, DetectorState, StopReason, VoiceActivityService
from tests.fixtures.audio.fixture_builder import build_vad_scenario, generate_sine_pcm


class TestVadSegmentation(unittest.TestCase):
    def test_excessive_noise_retains_full_capture_and_marks_review_required(self) -> None:
        cfg = build_config_from_dict(get_default_config_dict())
        svc = VoiceActivityService(cfg)
        scen = build_vad_scenario("excessive_noise")
        res = svc.analyze_pcm(scen.pcm_bytes)
        self.assertEqual(res.status, DetectorState.UNCERTAIN)
        self.assertTrue(res.usable_for_transcription)
        self.assertTrue(res.review_required)
        self.assertEqual(len(res.pcm_bytes), len(scen.pcm_bytes))
        self.assertIn(AudioQualityFlag.EXCESSIVE_BACKGROUND_NOISE, res.quality_flags)

    def test_quiet_onset_then_loud_body_preserves_quiet_start_and_no_audio_in_safe_dict(self) -> None:
        cfg = build_config_from_dict(get_default_config_dict())
        svc = VoiceActivityService(cfg)
        scen = build_vad_scenario("quiet_then_loud")
        res = svc.analyze_pcm(scen.pcm_bytes)
        self.assertEqual(res.status, DetectorState.COMPLETED)
        # Quiet burst starts at 0.40s = 6400 samples; pre-roll preserves audio from sample 0
        self.assertLessEqual(res.segment_start_sample, 6400)
        self.assertNotIn("pcm_bytes", res.to_safe_dict())

    def test_max_duration_reached_while_active_flags_possible_truncation(self) -> None:
        cfg = build_config_from_dict(get_default_config_dict())
        svc = VoiceActivityService(cfg)
        active = generate_sine_pcm(duration_seconds=1.2, amplitude=9000)
        res = svc.analyze_pcm(active, stop_reason=StopReason.MAX_DURATION_REACHED)
        self.assertFalse(res.complete)
        self.assertTrue(res.review_required)
        self.assertIn(AudioQualityFlag.UTTERANCE_POSSIBLY_TRUNCATED, res.quality_flags)
        self.assertEqual(res.error_code, "VAD_UTTERANCE_TRUNCATED")


if __name__ == "__main__":
    unittest.main()
