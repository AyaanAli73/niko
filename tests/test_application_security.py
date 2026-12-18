"""Security regression tests for Part 2.1 application launching."""

from __future__ import annotations

import unittest
from unittest.mock import patch

from jarvis_lite.commands.models import CommandResultStatus
from jarvis_lite.core.application import JarvisApplication


class TestApplicationSecurity(unittest.TestCase):
    def setUp(self) -> None:
        self.app = JarvisApplication()
        self.app.initialize()

    def tearDown(self) -> None:
        self.app.shutdown()

    def test_negated_compound_and_arbitrary_paths_never_launch(self) -> None:
        with patch("subprocess.Popen") as mock_popen, patch("os.system") as mock_sys:
            for payload in (
                "Don't open Chrome",
                "Do not launch Notepad",
                "Chrome mat kholo",
                "क्रोम मत खोलो",
                "Open Chrome and shut down my PC",
                "Open Chrome and search YouTube",
                "Open Notepad and type hello",
                r"Open C:\unknown\program.exe",
                "open cmd.exe",
                "open powershell.exe",
                "create a folder",
            ):
                res = self.app.command_service.process_text(payload)
                self.assertIn(
                    res.status,
                    {
                        CommandResultStatus.INVALID_INPUT,
                        CommandResultStatus.UNKNOWN_COMMAND,
                        CommandResultStatus.NOT_IMPLEMENTED,
                    },
                    f"Unexpected status {res.status} for {payload}",
                )
            mock_popen.assert_not_called()
            mock_sys.assert_not_called()

    def test_listing_and_dry_run_never_spawn_processes(self) -> None:
        with patch("subprocess.Popen") as mock_popen:
            self.app.command_service.process_text("apps --available")
            self.app.command_service.process_text("app status notepad")
            self.app.command_service.process_text("open notepad --dry-run")
            mock_popen.assert_not_called()


if __name__ == "__main__":
    unittest.main()
