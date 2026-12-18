"""Unit tests for pre-roll buffering, no duplicate frames, and immediate onset protection."""

from __future__ import annotations

import unittest

from jarvis_lite.config.defaults import get_default_config_dict
from jarvis_lite.config.loader import build_config_from_dict
from jarvis_lite.voice.vad import AudioFrame, DetectorState, PreRollRingBuffer, VoiceActivityService
from tests.fixtures.audio.fixture_builder import build_vad_scenario


class TestVadPreRoll(unittest.TestCase):
    def test_ring_buffer_capacity_and_clear(self) -> None:
        ring = PreRollRingBuffer(max_frames=3)
        for i in range(5):
            ring.push(AudioFrame(i, i * 320, (i + 1) * 320, 320, b"\x00" * 640))
        self.assertEqual(len(ring), 3)
        self.assertEqual(ring.earliest_sample(), 640)
        ring.clear()
        self.assertEqual(len(ring), 0)

    def test_preroll_retained_relates_to_onset_without_duplicating_or_exceeding_bounds(self) -> None:
        cfg = build_config_from_dict(get_default_config_dict())
        svc = VoiceActivityService(cfg)

        scen = build_vad_scenario("clean_utterance_with_preroll")
        res = svc.analyze_pcm(scen.pcm_bytes)
        self.assertEqual(res.status, DetectorState.COMPLETED)
        self.assertEqual(res.speech_start_sample, 12800)  # 0.80s
        # 300ms pre-roll = 4800 samples -> segment starts cleanly at 8000 (0.50s)
        self.assertEqual(res.segment_start_sample, 8000)
        self.assertAlmostEqual(res.pre_roll_retained_ms, 300.0, delta=0.1)
        expected_slice = scen.pcm_bytes[res.segment_start_sample * 2 : res.segment_end_sample * 2]
        self.assertEqual(res.pcm_bytes, expected_slice)

    def test_immediate_startup_speech_retains_sample_zero_without_dropping_first_word(self) -> None:
        cfg = build_config_from_dict(get_default_config_dict())
        svc = VoiceActivityService(cfg)
        scen = build_vad_scenario("immediate_onset")
        res = svc.analyze_pcm(scen.pcm_bytes)
        self.assertEqual(res.status, DetectorState.COMPLETED)
        self.assertEqual(res.speech_start_sample, 0)
        self.assertEqual(res.segment_start_sample, 0)
        self.assertEqual(res.pre_roll_retained_ms, 0.0)


if __name__ == "__main__":
    unittest.main()
