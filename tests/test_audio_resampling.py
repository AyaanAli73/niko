"""Unit tests for pure-Python stereo-to-mono downmixing and anti-aliased resampling."""

from __future__ import annotations

import unittest

from jarvis_lite.voice.models import TARGET_CAPTURE_FORMAT, AudioFormat
from jarvis_lite.voice.resampler import (
    downmix_to_mono_int16,
    normalize_pcm_to_target,
    resample_mono_int16,
)
from jarvis_lite.voice.signal_metrics import compute_signal_metrics
from tests.fixtures.audio.fixture_builder import generate_impulse_pcm, generate_sine_pcm


class TestAudioResampling(unittest.TestCase):
    def test_stereo_to_mono_downmix_halves_bytes_cleanly(self) -> None:
        stereo = generate_sine_pcm(
            sample_rate=16000, duration_seconds=0.5, freq_hz=440.0, amplitude=8000, channels=2
        )
        mono = downmix_to_mono_int16(stereo, 2)
        self.assertEqual(len(mono), len(stereo) // 2)
        met = compute_signal_metrics(mono, TARGET_CAPTURE_FORMAT)
        self.assertFalse(met.is_silence)

    def test_resample_48k_and_44k_to_16k_preserve_duration(self) -> None:
        for src_rate in (48000, 44100, 8000):
            pcm = generate_sine_pcm(
                sample_rate=src_rate,
                duration_seconds=0.5,
                freq_hz=440.0,
                amplitude=10000,
                channels=2,
            )
            out, applied = normalize_pcm_to_target(
                pcm, AudioFormat(sample_rate=src_rate, channels=2), TARGET_CAPTURE_FORMAT
            )
            self.assertTrue(applied)
            expected = TARGET_CAPTURE_FORMAT.expected_bytes(0.5)
            self.assertLessEqual(abs(len(out) - expected), 4)

    def test_anti_aliasing_suppresses_high_frequency_tone_on_downsampling(self) -> None:
        # 18 kHz tone @ 48 kHz exceeds 16 kHz Nyquist (8 kHz) and should be strongly attenuated.
        high = generate_sine_pcm(
            sample_rate=48000, duration_seconds=0.4, freq_hz=18000.0, amplitude=20000, channels=1
        )
        out = resample_mono_int16(high, src_rate=48000, dst_rate=16000)
        met = compute_signal_metrics(out, TARGET_CAPTURE_FORMAT)
        self.assertLess(met.rms_dbfs, -25.0)

    def test_impulse_normalization_remains_finite_and_bounded(self) -> None:
        imp = generate_impulse_pcm(sample_rate=48000, duration_seconds=0.2, peak=20000)
        out, _ = normalize_pcm_to_target(
            imp, AudioFormat(sample_rate=48000, channels=1), TARGET_CAPTURE_FORMAT
        )
        met = compute_signal_metrics(out, TARGET_CAPTURE_FORMAT)
        self.assertFalse(met.is_clipped)
        self.assertGreater(met.peak_amplitude, 0.0)


if __name__ == "__main__":
    unittest.main()
