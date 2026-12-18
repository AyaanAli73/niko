"""Unit tests for audio format validation and hardware negotiation."""

from __future__ import annotations

import unittest

from jarvis_lite.voice.audio_format import negotiate_capture_format, validate_pcm_format
from jarvis_lite.voice.backend import FakeAudioBackend, RawAudioDeviceRecord
from jarvis_lite.voice.devices import enumerate_input_devices
from jarvis_lite.voice.errors import VoiceCaptureError
from jarvis_lite.voice.models import TARGET_CAPTURE_FORMAT, AudioFormat


class TestAudioFormat(unittest.TestCase):
    def test_prefers_16khz_mono_int16_when_supported(self) -> None:
        fake = FakeAudioBackend()
        dev = enumerate_input_devices(fake)[0]
        fmt = negotiate_capture_format(fake, dev)
        self.assertEqual(fmt, TARGET_CAPTURE_FORMAT)

    def test_falls_back_to_supported_native_48k_stereo(self) -> None:
        fake = FakeAudioBackend(
            devices=[RawAudioDeviceRecord(0, "Realtek Array", "Windows WASAPI", 2, 0, 48000.0)],
            supported_formats={0: {(48000, 2)}},
        )
        dev = enumerate_input_devices(fake)[0]
        fmt = negotiate_capture_format(fake, dev)
        self.assertEqual(fmt.sample_rate, 48000)
        self.assertEqual(fmt.channels, 2)

    def test_rejects_when_no_supported_format_exists(self) -> None:
        fake = FakeAudioBackend(
            devices=[RawAudioDeviceRecord(0, "Broken Mic", "MME", 1, 0, 44100.0)],
            supported_formats={0: set()},
        )
        dev = enumerate_input_devices(fake)[0]
        with self.assertRaises(VoiceCaptureError) as ctx:
            negotiate_capture_format(fake, dev)
        self.assertEqual(ctx.exception.error_code, "AUDIO_FORMAT_UNSUPPORTED")

    def test_validate_pcm_format_rejects_invalid_params(self) -> None:
        with self.assertRaises(VoiceCaptureError):
            validate_pcm_format(AudioFormat(sample_rate=4000, channels=1))
        with self.assertRaises(VoiceCaptureError):
            validate_pcm_format(AudioFormat(sample_rate=16000, channels=4))


if __name__ == "__main__":
    unittest.main()
