"""Unit tests for AdaptiveNoiseEstimator rolling quiet statistics and freezing."""

from __future__ import annotations

import unittest

from jarvis_lite.voice.vad import AdaptiveNoiseEstimator


class TestNoiseEstimator(unittest.TestCase):
    def test_tracks_quiet_room_and_freezes_during_speech_activity(self) -> None:
        est = AdaptiveNoiseEstimator(history_frames=30, device_id="mic_1")
        for val in (-62.0, -61.5, -62.2, -61.8, -62.1, -61.9):
            out = est.observe_quiet_frame(val, allow_update=True)
        self.assertTrue(out.reliable)
        assert out.noise_floor_dbfs is not None
        self.assertAlmostEqual(out.noise_floor_dbfs, -62.0, delta=1.0)

        # Speech frames with allow_update=False must NOT elevate the noise floor
        floor_before = out.noise_floor_dbfs
        for _ in range(25):
            est.observe_quiet_frame(-18.0, allow_update=False)
        self.assertEqual(est.current_estimate().noise_floor_dbfs, floor_before)

    def test_rejects_clipped_frames_and_invalidates_on_device_change(self) -> None:
        est = AdaptiveNoiseEstimator(history_frames=20, device_id="mic_a")
        for _ in range(8):
            est.observe_quiet_frame(-58.0, allow_update=True)
        self.assertTrue(est.current_estimate().reliable)

        est.observe_quiet_frame(-5.0, clipping_count=10, allow_update=True)
        self.assertLess(float(est.current_estimate().noise_floor_dbfs or 0.0), -50.0)

        invalidated = est.ensure_device("mic_b")
        self.assertTrue(invalidated)
        self.assertFalse(est.current_estimate().reliable)
        self.assertIsNone(est.current_estimate().noise_floor_dbfs)
        self.assertEqual(est.current_estimate().uncertain_reason, "device_changed")


if __name__ == "__main__":
    unittest.main()
