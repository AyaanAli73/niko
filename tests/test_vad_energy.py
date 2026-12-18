"""Unit tests for frame-level PCM energy, RMS, clipping, and overflow-safe arithmetic."""

from __future__ import annotations

import math
import unittest

from jarvis_lite.voice.vad import VAD_DBFS_FLOOR, AudioFrame, VadError, compute_frame_features
from tests.fixtures.audio.fixture_builder import (
    generate_clipped_pcm,
    generate_silence_pcm,
    generate_sine_pcm,
)


class TestVadEnergy(unittest.TestCase):
    def test_digital_silence_uses_finite_floor_without_nan(self) -> None:
        frame = AudioFrame(0, 0, 320, 320, generate_silence_pcm(duration_seconds=0.02))
        feat = compute_frame_features(frame, noise_floor_dbfs=-60.0)
        self.assertEqual(feat.rms_dbfs, VAD_DBFS_FLOOR)
        self.assertTrue(math.isfinite(feat.rms_dbfs))
        self.assertEqual(feat.clipping_count, 0)

    def test_extreme_int16_samples_do_not_overflow_and_report_clipping(self) -> None:
        frame = AudioFrame(0, 0, 320, 320, generate_clipped_pcm(duration_seconds=0.02))
        feat = compute_frame_features(frame)
        self.assertGreater(feat.rms_dbfs, -1.0)
        self.assertGreater(feat.clipping_count, 100)

    def test_sine_frame_computes_margin_and_rejects_odd_bytes(self) -> None:
        frame = AudioFrame(0, 0, 320, 320, generate_sine_pcm(duration_seconds=0.02, amplitude=8192))
        feat = compute_frame_features(frame, noise_floor_dbfs=-60.0)
        self.assertIsNotNone(feat.activity_margin_db)
        assert feat.activity_margin_db is not None
        self.assertGreater(feat.activity_margin_db, 40.0)

        with self.assertRaises(VadError):
            compute_frame_features(AudioFrame(1, 320, 321, 1, b"\x00\x01\x02"))


if __name__ == "__main__":
    unittest.main()
