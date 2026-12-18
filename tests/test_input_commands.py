"""Command parsing, English/Hindi/Hinglish routing, and JSON serialization tests for Part 2.3."""

from __future__ import annotations

import json
import unittest
from unittest.mock import patch

from jarvis_lite.commands.models import CommandResultStatus
from jarvis_lite.core.application import JarvisApplication
from jarvis_lite.tools.input_control.models import (
    CleanupStatus,
    InputActionResult,
    InputActionStatus,
    InputOperation,
    InputVerificationLevel,
)


class TestInputCommands(unittest.TestCase):
    def setUp(self) -> None:
        self.app = JarvisApplication()
        self.app.initialize()

    def tearDown(self) -> None:
        self.app.shutdown()

    def test_mouse_and_keyboard_phrase_routing_and_quote_preservation(self) -> None:
        cases = [
            ("mouse position", "mouse.position", InputOperation.MOUSE_POSITION),
            ("cursor kahan hai", "mouse.position", InputOperation.MOUSE_POSITION),
            ("move mouse to 500 300 --dry-run", "mouse.move", InputOperation.MOUSE_MOVE),
            ("move mouse by 50 -20 --dry-run", "mouse.move_relative", InputOperation.MOUSE_MOVE_RELATIVE),
            ("right click at 500 300 --dry-run", "mouse.click", InputOperation.MOUSE_CLICK),
            ("double click at 500 300 --dry-run", "mouse.double_click", InputOperation.MOUSE_DOUBLE_CLICK),
            ("neeche scroll karo --dry-run", "mouse.scroll", InputOperation.MOUSE_SCROLL),
            ("drag mouse from 300 300 to 500 300 --dry-run", "mouse.drag", InputOperation.MOUSE_DRAG),
            ("press enter in notepad --dry-run", "keyboard.press", InputOperation.KEY_PRESS),
            ("press tab 3 times in notepad --dry-run", "keyboard.repeat", InputOperation.KEY_REPEAT),
            ("press ctrl+c in notepad --dry-run", "keyboard.shortcut", InputOperation.KEY_SHORTCUT),
            ("notepad mein ctrl+a dabao --dry-run", "keyboard.shortcut", InputOperation.KEY_SHORTCUT),
            ('type "Hello & do not stop" into notepad --dry-run', "keyboard.type_text", InputOperation.TYPE_TEXT),
            ('notepad mein "नमस्ते" likho --dry-run', "keyboard.type_text", InputOperation.TYPE_TEXT),
            ("stop automation", "automation.stop", InputOperation.STOP_AUTOMATION),
        ]

        for phrase, expected_cmd, op in cases:
            fake = InputActionResult(
                request_id="req1",
                operation=op,
                target_app_id="notepad" if "notepad" in phrase else None,
                target_reference="W1" if "notepad" in phrase else None,
                status=InputActionStatus.DRY_RUN_COMPLETED,
                verification_level=InputVerificationLevel.NOT_EXECUTED,
                cleanup_status=CleanupStatus.NOT_NEEDED,
                safe_message="Dry-run validated.",
            )
            with patch(
                "jarvis_lite.tools.input_control.executor.InputExecutor.execute",
                return_value=fake,
            ) as mock_exec:
                res = self.app.command_service.process_text(phrase)

            self.assertEqual(res.command_id, expected_cmd, f"Failed routing for: {phrase}")
            self.assertEqual(res.status, CommandResultStatus.SUCCESS, f"Unexpected status for: {phrase}")
            json.dumps(res.to_json_envelope())

            # Verify exact literal case/Hindi payload preserved inside quotes
            if phrase == 'type "Hello & do not stop" into notepad --dry-run':
                req = mock_exec.call_args[0][0]
                self.assertEqual(req.arguments["text"], "Hello & do not stop")
                self.assertEqual(req.target, "notepad")
            elif phrase == 'notepad mein "नमस्ते" likho --dry-run':
                req = mock_exec.call_args[0][0]
                self.assertEqual(req.arguments["text"], "नमस्ते")
                self.assertEqual(req.target, "notepad")

    def test_click_named_ui_element_not_implemented(self) -> None:
        res = self.app.command_service.process_text("click the first youtube video")
        self.assertEqual(res.command_id, "mouse.click")
        self.assertEqual(res.status, CommandResultStatus.NOT_IMPLEMENTED)

    def test_live_mouse_position_read_only_returns_coordinates(self) -> None:
        res = self.app.command_service.process_text("mouse position")
        self.assertEqual(res.command_id, "mouse.position")
        self.assertEqual(res.status, CommandResultStatus.SUCCESS)
        self.assertIn("observed_coordinates", res.data)


if __name__ == "__main__":
    unittest.main()
