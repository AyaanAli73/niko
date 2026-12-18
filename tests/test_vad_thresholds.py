"""Unit tests for hysteresis threshold computation, clamping, and validation."""

from __future__ import annotations

import unittest
from dataclasses import replace

from jarvis_lite.config.defaults import get_default_config_dict
from jarvis_lite.config.loader import build_config_from_dict
from jarvis_lite.voice.vad import NoiseEstimate, VadError, resolve_effective_thresholds


class TestVadThresholds(unittest.TestCase):
    def test_uncalibrated_falls_back_to_safe_fixed_hysteresis(self) -> None:
        vad_cfg = build_config_from_dict(get_default_config_dict()).voice.vad
        thr = resolve_effective_thresholds(vad_cfg, None)
        self.assertEqual(thr.onset_dbfs, -42.0)
        self.assertEqual(thr.offset_dbfs, -48.0)
        self.assertFalse(thr.adaptive_applied)
        self.assertTrue(thr.uncertain)

    def test_adaptive_thresholds_raise_safely_and_flag_excessive_noise(self) -> None:
        vad_cfg = build_config_from_dict(get_default_config_dict()).voice.vad
        mod_noise = NoiseEstimate(noise_floor_dbfs=-45.0, sample_frame_count=20, reliable=True)
        thr_mod = resolve_effective_thresholds(vad_cfg, mod_noise)
        self.assertEqual(thr_mod.onset_dbfs, -35.0)
        self.assertEqual(thr_mod.offset_dbfs, -39.0)
        self.assertFalse(thr_mod.excessive_noise)

        high_noise = NoiseEstimate(noise_floor_dbfs=-18.0, sample_frame_count=20, reliable=True)
        thr_high = resolve_effective_thresholds(vad_cfg, high_noise)
        self.assertTrue(thr_high.excessive_noise)
        self.assertTrue(thr_high.uncertain)
        self.assertGreaterEqual(thr_high.onset_dbfs - thr_high.offset_dbfs, 2.0)

    def test_invalid_contradictory_thresholds_raise_error(self) -> None:
        vad_cfg = build_config_from_dict(get_default_config_dict()).voice.vad
        bad = replace(vad_cfg, fixed_onset_dbfs=-50.0, fixed_offset_dbfs=-45.0)
        with self.assertRaises(VadError) as ctx:
            resolve_effective_thresholds(bad, None)
        self.assertEqual(ctx.exception.error_code, "VAD_THRESHOLD_INVALID")


if __name__ == "__main__":
    unittest.main()
