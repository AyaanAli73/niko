"""Integration tests for all built-in command handlers."""

from __future__ import annotations

import json
import unittest

from niko.commands.models import CommandResultStatus
from niko.core.application import NikoApplication


class TestCommandHandlers(unittest.TestCase):
    def setUp(self) -> None:
        self.app = NikoApplication()
        self.app.initialize()

    def tearDown(self) -> None:
        self.app.shutdown()

    def test_all_core_handlers(self) -> None:
        svc = self.app.command_service
        for cmd in (
            "hello niko",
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
