"""Unit tests for audio device discovery, loopback filtering, and disambiguation."""

from __future__ import annotations

import unittest

from jarvis_lite.voice.backend import FakeAudioBackend, RawAudioDeviceRecord
from jarvis_lite.voice.device_selection import revalidate_selected_device, select_input_device
from jarvis_lite.voice.devices import enumerate_input_devices
from jarvis_lite.voice.errors import VoiceCaptureError


class TestAudioDevices(unittest.TestCase):
    def test_excludes_speaker_and_loopback_devices_by_default(self) -> None:
        fake = FakeAudioBackend()
        devs = enumerate_input_devices(fake, include_excluded=False)
        self.assertEqual(len(devs), 1)
        self.assertEqual(devs[0].name, "Default Synthetic Microphone")

        with_excluded = enumerate_input_devices(fake, include_excluded=True)
        self.assertEqual(len(with_excluded), 2)
        self.assertFalse(with_excluded[1].is_selectable)
        self.assertIn("stereo mix", str(with_excluded[1].exclusion_reason))

    def test_duplicate_names_disambiguated_and_ambiguous_query_rejected(self) -> None:
        fake = FakeAudioBackend(
            devices=[
                RawAudioDeviceRecord(1, "Microphone Array", "MME", 2, 0, 44100.0),
                RawAudioDeviceRecord(9, "Microphone Array", "Windows WASAPI", 2, 0, 48000.0),
            ],
            default_input=9,
        )
        devs = enumerate_input_devices(fake)
        self.assertEqual(len(devs), 2)
        self.assertNotEqual(devs[0].device_id, devs[1].device_id)
        self.assertNotEqual(devs[0].disambiguated_label, devs[1].disambiguated_label)

        amb = select_input_device(devs, requested="Microphone Array")
        self.assertIsNone(amb.selected)
        self.assertEqual(amb.error_code, "MICROPHONE_AMBIGUOUS")
        self.assertEqual(len(amb.candidates), 2)

        by_idx = select_input_device(devs, requested="1")
        self.assertIsNotNone(by_idx.selected)
        self.assertEqual(by_idx.selected.device_index, 1)

        by_id = select_input_device(devs, requested=devs[0].device_id)
        self.assertIsNotNone(by_id.selected)
        self.assertEqual(by_id.selected.device_id, devs[0].device_id)

    def test_disconnect_revalidation_fails_closed_without_silent_fallback(self) -> None:
        fake = FakeAudioBackend(
            devices=[
                RawAudioDeviceRecord(1, "USB Mic A", "MME", 1, 0, 44100.0),
                RawAudioDeviceRecord(2, "Internal Mic B", "MME", 1, 0, 44100.0),
            ],
            default_input=1,
        )
        devs = enumerate_input_devices(fake)
        selected = select_input_device(devs, requested="USB Mic A").selected
        assert selected is not None

        # Unplug USB Mic A; only Internal Mic B remains
        fake.devices = [RawAudioDeviceRecord(2, "Internal Mic B", "MME", 1, 0, 44100.0)]
        with self.assertRaises(VoiceCaptureError) as ctx:
            revalidate_selected_device(fake, selected)
        self.assertEqual(ctx.exception.error_code, "MICROPHONE_DISCONNECTED")


if __name__ == "__main__":
    unittest.main()
