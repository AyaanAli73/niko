"""Unit tests for EndpointDetector state transitions, onset confirmation, and hysteresis."""

from __future__ import annotations

import unittest

from jarvis_lite.config.defaults import get_default_config_dict
from jarvis_lite.config.loader import build_config_from_dict
from jarvis_lite.voice.activity.state_machine import transition_detector_state
from jarvis_lite.voice.vad import DetectorState, EndpointDetector, FrameSplitter, VadError
from tests.fixtures.audio.fixture_builder import build_vad_scenario


class TestVadStateMachine(unittest.TestCase):
    def test_invalid_detector_state_transition_raises(self) -> None:
        with self.assertRaises(VadError):
            transition_detector_state(DetectorState.IDLE, DetectorState.ACTIVE)
        with self.assertRaises(VadError):
            transition_detector_state(DetectorState.COMPLETED, DetectorState.ACTIVE)

    def test_isolated_click_does_not_confirm_utterance_while_sustained_speech_does(self) -> None:
        vad_cfg = build_config_from_dict(get_default_config_dict()).voice.vad
        click_scen = build_vad_scenario("transient_click")
        det_click = EndpointDetector(vad_cfg)
        for fr in FrameSplitter(frame_duration_ms=20).feed(click_scen.pcm_bytes):
            det_click.process_frame(fr)
        sum_click = det_click.finalize_summary()
        self.assertEqual(sum_click.terminal_state, DetectorState.NO_ACTIVITY)
        self.assertFalse(sum_click.speech_detected)

        utt_scen = build_vad_scenario("clean_utterance_with_preroll")
        det_utt = EndpointDetector(vad_cfg)
        for fr in FrameSplitter(frame_duration_ms=20).feed(utt_scen.pcm_bytes):
            det_utt.process_frame(fr)
        sum_utt = det_utt.finalize_summary()
        self.assertEqual(sum_utt.terminal_state, DetectorState.COMPLETED)
        self.assertTrue(sum_utt.speech_detected)
        self.assertEqual(sum_utt.speech_start_sample, utt_scen.expected_speech_start_sample)


if __name__ == "__main__":
    unittest.main()
