"""Tests for English, Hindi, and Hinglish window command routing and JSON contracts."""

from __future__ import annotations

import json
import unittest
from unittest.mock import patch

from jarvis_lite.commands.models import CommandResultStatus
from jarvis_lite.core.application import JarvisApplication
from jarvis_lite.tools.window_management.models import (
    WindowActionResult,
    WindowActionStatus,
    WindowOperation,
)


class TestWindowCommands(unittest.TestCase):
    def setUp(self) -> None:
        self.app = JarvisApplication()
        self.app.initialize()

    def tearDown(self) -> None:
        self.app.shutdown()

    def test_natural_language_window_commands_route_and_serialize(self) -> None:
        cases = [
            ("focus chrome --dry-run", "windows.focus", WindowOperation.FOCUS),
            ("chrome saamne lao --dry-run", "windows.focus", WindowOperation.FOCUS),
            ("minimize chrome --dry-run", "windows.minimize", WindowOperation.MINIMIZE),
            ("chrome minimize karo --dry-run", "windows.minimize", WindowOperation.MINIMIZE),
            ("maximize notepad --dry-run", "windows.maximize", WindowOperation.MAXIMIZE),
            ("notepad bada kar do --dry-run", "windows.maximize", WindowOperation.MAXIMIZE),
            ("restore chrome --dry-run", "windows.restore", WindowOperation.RESTORE),
            ("chrome normal karo --dry-run", "windows.restore", WindowOperation.RESTORE),
            ("snap chrome left --dry-run", "windows.place", WindowOperation.PLACE),
            ("center notepad --dry-run", "windows.place", WindowOperation.PLACE),
            ("resize notepad 800 600 --dry-run", "windows.resize", WindowOperation.RESIZE),
            ("move notepad to 100 100 --dry-run", "windows.move", WindowOperation.MOVE),
            ("calculator band karo --dry-run", "windows.close", WindowOperation.CLOSE),
        ]
        for phrase, expected_cmd, op in cases:
            fake = WindowActionResult(
                request_id="r1",
                operation=op,
                app_id="google_chrome",
                target_reference="W1",
                status=WindowActionStatus.DRY_RUN_COMPLETED,
                message="Dry-run ok.",
            )
            with patch("jarvis_lite.tools.windows.WindowToolService._run_action", return_value=fake):
                res = self.app.command_service.process_text(phrase)
            self.assertEqual(res.command_id, expected_cmd, f"Failed for: {phrase}")
            self.assertEqual(res.status, CommandResultStatus.SUCCESS)
            json.dumps(res.to_json_envelope())

    def test_read_only_monitors_windows_active_and_future_files(self) -> None:
        r_mon = self.app.command_service.process_text("monitors")
        self.assertEqual(r_mon.command_id, "monitors.list")

        r_files = self.app.command_service.process_text("edit a file")
        self.assertEqual(r_files.status, CommandResultStatus.NOT_IMPLEMENTED)
        self.assertIn("Phase 04", r_files.message)


if __name__ == "__main__":
    unittest.main()
