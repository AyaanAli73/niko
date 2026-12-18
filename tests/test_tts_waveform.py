"""Tests for TTS waveform validation, PCM16 conversion, duration limits, & opt-in WAV export."""

from __future__ import annotations

import math
import tempfile
import unittest
from pathlib import Path

from jarvis_lite.voice.synthesis.errors import TtsError
from jarvis_lite.voice.synthesis.waveform_validation import (
    export_tts_wav,
    validate_and_pack_waveform,
)


class TestTtsWaveform(unittest.TestCase):
    def test_valid_clamping_nan_and_duration_rejection(self) -> None:
        wf = validate_and_pack_waveform([0.0, 1.5, -1.5, 0.25] * 600, sample_rate=24000, max_seconds=30.0)
        self.assertEqual(wf.sample_rate, 24000)
        self.assertEqual(wf.channels, 1)
        self.assertEqual(wf.frame_count, 2400)
        self.assertEqual(wf.clipped_samples, 1200)
        self.assertEqual(len(wf.pcm16_bytes), 4800)

        with self.assertRaises(TtsError) as ctx_empty:
            validate_and_pack_waveform([])
        self.assertEqual(ctx_empty.exception.error_code, "TTS_WAVEFORM_INVALID")

        with self.assertRaises(TtsError) as ctx_nan:
            validate_and_pack_waveform([0.0, math.nan])
        self.assertEqual(ctx_nan.exception.error_code, "TTS_WAVEFORM_INVALID")

        with self.assertRaises(TtsError) as ctx_dur:
            validate_and_pack_waveform([0.1] * 2400, sample_rate=24000, max_seconds=0.05)
        self.assertEqual(ctx_dur.exception.error_code, "TTS_DURATION_EXCEEDED")

    def test_wav_export_disabled_by_default_and_no_overwrite(self) -> None:
        wf = validate_and_pack_waveform([0.1] * 2400)
        with tempfile.TemporaryDirectory() as td:
            exp_dir = Path(td)
            with self.assertRaises(TtsError) as ctx:
                export_tts_wav(wf, export_dir=exp_dir, filename="out.wav", allow_export=False)
            self.assertEqual(ctx.exception.error_code, "TTS_DOWNLOAD_NOT_AUTHORIZED")

            saved = export_tts_wav(wf, export_dir=exp_dir, filename="out.wav", allow_export=True)
            self.assertTrue(saved.is_file())
            with self.assertRaises(FileExistsError):
                export_tts_wav(wf, export_dir=exp_dir, filename="out.wav", allow_export=True)
