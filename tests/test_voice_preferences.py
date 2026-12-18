"""Tests for voice presets, speech speed mapping, & trusted user preference commands."""

from __future__ import annotations

import unittest
from pathlib import Path

from jarvis_lite.commands.models import CommandResultStatus, InputSource
from jarvis_lite.core.application import JarvisApplication
from jarvis_lite.responses import map_kokoro_speed_to_sapi_rate, resolve_speech_speed


class TestVoicePreferences(unittest.TestCase):
    def test_speed_presets_and_sapi_rate_mapping(self) -> None:
        self.assertEqual(resolve_speech_speed("slow"), 0.85)
        self.assertEqual(resolve_speech_speed("natural"), 1.0)
        self.assertEqual(resolve_speech_speed("fast"), 1.2)
        with self.assertRaises(ValueError):
            resolve_speech_speed(3.5)
        self.assertEqual(map_kokoro_speed_to_sapi_rate(1.0), 0)
        self.assertEqual(map_kokoro_speed_to_sapi_rate(1.2), 2)
        self.assertEqual(map_kokoro_speed_to_sapi_rate(0.8), -2)

    def test_trusted_user_commands_update_personality_and_speed_cleanly(self) -> None:
        app = JarvisApplication(project_root=Path("."))
        app.initialize()
        try:
            cs = app.command_service
            assert cs is not None
            r1 = cs.process_text("set personality friendly", input_source=InputSource.CLI_INTERACTIVE)
            self.assertEqual(r1.status, CommandResultStatus.SUCCESS)
            self.assertEqual(r1.data["preset"], "friendly")

            r2 = cs.process_text("set speech speed 1.1", input_source=InputSource.CLI_INTERACTIVE)
            self.assertEqual(r2.status, CommandResultStatus.SUCCESS)
            self.assertAlmostEqual(r2.data["speed"], 1.1, places=2)

            r3 = cs.process_text("personality status", input_source=InputSource.CLI_INTERACTIVE)
            self.assertEqual(r3.status, CommandResultStatus.SUCCESS)
            self.assertEqual(r3.data["preset"], "friendly")
            self.assertAlmostEqual(r3.data["speech_speed"], 1.1, places=2)
        finally:
            app.shutdown()
