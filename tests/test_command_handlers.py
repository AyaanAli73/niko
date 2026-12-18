"""Integration tests for all built-in command handlers."""

from __future__ import annotations

import json
import unittest

from jarvis_lite.commands.models import CommandResultStatus
from jarvis_lite.core.application import JarvisApplication


class TestCommandHandlers(unittest.TestCase):
    def setUp(self) -> None:
        self.app = JarvisApplication()
        self.app.initialize()

    def tearDown(self) -> None:
        self.app.shutdown()

    def test_all_core_handlers(self) -> None:
        svc = self.app.command_service
        for cmd in (
            "hello jarvis",
            "about",
            "version",
            "capabilities",
            "help",
            "help ram",
            "status",
            "hardware",
            "ram",
            "cpu",
            "storage",
            "resources",
            "config",
            "config --sources",
            "config --effective",
            "config --validate",
            "profile",
            "doctor",
            "environment",
            "diagnostics",
            "session",
            "clear",
            "exit",
        ):
            res = svc.process_text(cmd)
            self.assertIn(
                res.status,
                {CommandResultStatus.SUCCESS, CommandResultStatus.WARNING},
                f"Command '{cmd}' failed: {res.message}",
            )
            # Ensure JSON serializable
            json.dumps(res.to_json_envelope())


if __name__ == "__main__":
    unittest.main()
