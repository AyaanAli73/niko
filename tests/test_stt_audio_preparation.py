"""Tests for Part 6.3 canonical PCM validation and VAD/overflow rejection rules."""

from __future__ import annotations

import unittest

from jarvis_lite.config.schema import VoiceSttConfig
from jarvis_lite.voice.models import TARGET_CAPTURE_FORMAT, AudioFormat
from jarvis_lite.voice.recognition.audio_preparation import validate_and_prepare_audio
from jarvis_lite.voice.recognition.errors import SttError
from jarvis_lite.voice.recognition.models import RecognitionRequest


class TestSttAudioPreparation(unittest.TestCase):
    def setUp(self) -> None:
        self._cfg = VoiceSttConfig(enabled=True, maximum_audio_seconds=30)

    def test_rejects_non_canonical_format(self) -> None:
        bad_fmt = AudioFormat(sample_rate=48000, channels=2, sample_width_bytes=2)
        with self.assertRaises(SttError) as ctx:
            validate_and_prepare_audio(
                RecognitionRequest(pcm_bytes=b"\x00\x01" * 4800, audio_format=bad_fmt),
                config=self._cfg,
            )
        self.assertEqual(ctx.exception.code, "STT_AUDIO_REJECTED")

    def test_rejects_too_short_too_long_and_corrupted_audio(self) -> None:
        # < 100 ms (< 1600 samples)
        with self.assertRaises(SttError) as ctx_short:
            validate_and_prepare_audio(RecognitionRequest(pcm_bytes=b"\x01\x00" * 500), config=self._cfg)
        self.assertEqual(ctx_short.exception.code, "STT_AUDIO_REJECTED")

        # > 30 s (> 480,000 samples)
        with self.assertRaises(SttError) as ctx_long:
            validate_and_prepare_audio(RecognitionRequest(pcm_bytes=b"\x01\x00" * 490000), config=self._cfg)
        self.assertEqual(ctx_long.exception.code, "STT_AUDIO_REJECTED")

        # Corrupted / overflow
        with self.assertRaises(SttError) as ctx_ovf:
            validate_and_prepare_audio(
                RecognitionRequest(pcm_bytes=b"\x01\x00" * 4000, vad_quality_flags=("INPUT_OVERFLOW",)),
                config=self._cfg,
            )
        self.assertEqual(ctx_ovf.exception.code, "STT_AUDIO_REJECTED")

        # VAD no speech
        with self.assertRaises(SttError) as ctx_ns:
            validate_and_prepare_audio(
                RecognitionRequest(pcm_bytes=b"\x01\x00" * 4000, vad_no_speech=True, vad_uncertain=False),
                config=self._cfg,
            )
        self.assertEqual(ctx_ns.exception.code, "STT_AUDIO_REJECTED")

    def test_accepts_canonical_pcm_and_preserves_uncertain_warning(self) -> None:
        prep = validate_and_prepare_audio(
            RecognitionRequest(
                pcm_bytes=b"\x10\x00" * 8000,
                audio_format=TARGET_CAPTURE_FORMAT,
                vad_uncertain=True,
                vad_quality_flags=("EXCESSIVE_BACKGROUND_NOISE",),
            ),
            config=self._cfg,
        )
        self.assertEqual(prep.sample_count, 8000)
        self.assertAlmostEqual(prep.audio_duration_ms, 500.0, places=1)
        self.assertEqual(len(prep.warnings), 2)


if __name__ == "__main__":
    unittest.main()
