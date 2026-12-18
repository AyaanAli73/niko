"""End-to-end command routing tests for Part 2.4 English, Hindi, and Hinglish commands."""

from __future__ import annotations

import json
import unittest
from unittest.mock import patch

from jarvis_lite.commands.models import CommandResultStatus
from jarvis_lite.core.application import JarvisApplication
from jarvis_lite.tools.system_control.models import (
    SystemControlOperation,
    SystemControlResult,
    SystemControlStatus,
    SystemVerificationLevel,
)


class TestSystemControlCommands(unittest.TestCase):
    def setUp(self) -> None:
        self.app = JarvisApplication()
        self.app.initialize()

    def tearDown(self) -> None:
        self.app.shutdown()

    def test_audio_english_hindi_hinglish_command_routing_mocked(self) -> None:
        cases = [
            ("volume", "audio.get_volume", SystemControlOperation.AUDIO_GET_VOLUME),
            ("volume kitna hai", "audio.get_volume", SystemControlOperation.AUDIO_GET_VOLUME),
            ("अभी वॉल्यूम कितना है", "audio.get_volume", SystemControlOperation.AUDIO_GET_VOLUME),
            ("volume 40", "audio.set_volume", SystemControlOperation.AUDIO_SET_VOLUME),
            ("set volume to 50", "audio.set_volume", SystemControlOperation.AUDIO_SET_VOLUME),
            ("volume 40 --dry-run", "audio.set_volume", SystemControlOperation.AUDIO_SET_VOLUME),
            ("वॉल्यूम 40 प्रतिशत करो", "audio.set_volume", SystemControlOperation.AUDIO_SET_VOLUME),
            ("increase volume by 10", "audio.increase_volume", SystemControlOperation.AUDIO_INCREASE_VOLUME),
            ("awaaz thodi badhao", "audio.increase_volume", SystemControlOperation.AUDIO_INCREASE_VOLUME),
            ("awaaz kam karo", "audio.decrease_volume", SystemControlOperation.AUDIO_DECREASE_VOLUME),
            ("आवाज़ कम करो", "audio.decrease_volume", SystemControlOperation.AUDIO_DECREASE_VOLUME),
            ("mute", "audio.mute", SystemControlOperation.AUDIO_MUTE),
            ("sound mute kar do", "audio.mute", SystemControlOperation.AUDIO_MUTE),
            ("sound band karo", "audio.mute", SystemControlOperation.AUDIO_MUTE),
            ("unmute", "audio.unmute", SystemControlOperation.AUDIO_UNMUTE),
            ("audio devices", "audio.list_devices", SystemControlOperation.AUDIO_LIST_DEVICES),
        ]
        for phrase, expected_cmd, op in cases:
            fake = SystemControlResult(
                request_id="req",
                operation=op,
                target_reference="Mock Speaker",
                status=SystemControlStatus.DRY_RUN_COMPLETED,
                verification_level=SystemVerificationLevel.NOT_EXECUTED,
                requested_value=40,
                observed_value_before=50,
                observed_value_after=50,
                safe_message="Mocked audio result.",
            )
            with patch(
                "jarvis_lite.tools.system_control.audio_controller.AudioController.execute",
                return_value=fake,
            ):
                res = self.app.command_service.process_text(phrase)
            self.assertEqual(res.command_id, expected_cmd, f"Failed for: {phrase}")
            self.assertEqual(res.status, CommandResultStatus.SUCCESS, f"Unexpected status for: {phrase}")
            json.dumps(res.to_json_envelope())

    def test_invalid_volume_battery_brightness_power_dry_run_and_literal_typing(self) -> None:
        r_bad = self.app.command_service.process_text("volume 150")
        self.assertEqual(r_bad.command_id, "audio.set_volume")
        self.assertEqual(r_bad.status, CommandResultStatus.INVALID_INPUT)

        r_neg_vol = self.app.command_service.process_text("volume -10")
        self.assertEqual(r_neg_vol.command_id, "audio.set_volume")
        self.assertEqual(r_neg_vol.status, CommandResultStatus.INVALID_INPUT)

        r_bat = self.app.command_service.process_text("battery kitni bachi hai")
        self.assertEqual(r_bat.command_id, "battery.status")
        self.assertEqual(r_bat.status, CommandResultStatus.SUCCESS)

        r_br = self.app.command_service.process_text("brightness 50 --dry-run")
        self.assertEqual(r_br.command_id, "display.set_brightness")
        self.assertEqual(r_br.status, CommandResultStatus.NOT_AVAILABLE)  # display disabled by default

        r_shut_dry = self.app.command_service.process_text("shutdown computer --dry-run")
        self.assertEqual(r_shut_dry.command_id, "power.shutdown")
        self.assertEqual(r_shut_dry.status, CommandResultStatus.SUCCESS)

        # Sound band karo vs computer band karo vs bare band karo
        r_bare = self.app.command_service.process_text("band karo")
        self.assertEqual(r_bare.command_id, "system.clarify")
        self.assertEqual(r_bare.status, CommandResultStatus.INVALID_INPUT)

        # Part 2.3 literal text payload must NOT execute audio.set_volume
        with patch("jarvis_lite.tools.audio.AudioToolService.set_volume") as mock_vol:
            r_type = self.app.command_service.process_text('type "volume 40" into notepad --dry-run')
            self.assertEqual(r_type.command_id, "keyboard.type_text")
            mock_vol.assert_not_called()


if __name__ == "__main__":
    unittest.main()
