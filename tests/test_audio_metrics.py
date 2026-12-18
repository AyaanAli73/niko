"""Unit tests for NaN-free PCM RMS/Peak/dBFS metrics, silence, and clipping detection."""

from __future__ import annotations

import math
import unittest

from jarvis_lite.voice.models import TARGET_CAPTURE_FORMAT
from jarvis_lite.voice.signal_metrics import DBFS_FLOOR, compute_signal_metrics
from tests.fixtures.audio.fixture_builder import (
    generate_clipped_pcm,
    generate_silence_pcm,
    generate_sine_pcm,
)


class TestAudioMetrics(unittest.TestCase):
    def test_silence_returns_finite_floor_without_nan(self) -> None:
        sil = generate_silence_pcm(sample_rate=16000, duration_seconds=0.5)
        met = compute_signal_metrics(sil, TARGET_CAPTURE_FORMAT)
        self.assertTrue(met.is_silence)
        self.assertFalse(met.is_clipped)
        self.assertTrue(math.isfinite(met.rms_dbfs))
        self.assertTrue(math.isfinite(met.peak_dbfs))
        self.assertEqual(met.rms_dbfs, DBFS_FLOOR)

    def test_clipped_signal_detected_cleanly(self) -> None:
        clipped = generate_clipped_pcm(sample_rate=16000, duration_seconds=0.3)
        met = compute_signal_metrics(clipped, TARGET_CAPTURE_FORMAT)
        self.assertTrue(met.is_clipped)
        self.assertFalse(met.is_silence)
        self.assertGreater(met.clipping_count, 10)

    def test_normal_sine_reports_expected_dbfs_and_empty_is_safe(self) -> None:
        tone = generate_sine_pcm(sample_rate=16000, duration_seconds=0.5, amplitude=16384)
        met = compute_signal_metrics(tone, TARGET_CAPTURE_FORMAT)
        self.assertFalse(met.is_silence)
        self.assertFalse(met.is_clipped)
        self.assertAlmostEqual(met.duration_seconds, 0.5, delta=0.005)
        self.assertGreater(met.rms_dbfs, -12.0)

        empty = compute_signal_metrics(b"", TARGET_CAPTURE_FORMAT)
        self.assertTrue(empty.is_silence)
        self.assertEqual(empty.total_frames, 0)


if __name__ == "__main__":
    unittest.main()
