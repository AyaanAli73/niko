"""Security and pipeline tests for CommandService."""

from __future__ import annotations

import logging
import unittest
from io import StringIO
from unittest.mock import patch

from jarvis_lite.commands.models import CommandResultStatus
from jarvis_lite.core.application import JarvisApplication


class TestCommandServiceSecurity(unittest.TestCase):
    def setUp(self) -> None:
        self.app = JarvisApplication()
        self.app.initialize()

    def tearDown(self) -> None:
        self.app.shutdown()

    def test_arbitrary_shell_and_python_not_executed(self) -> None:
        svc = self.app.command_service
        with patch("subprocess.run") as mock_sub, patch("os.system") as mock_sys:
            for dangerous in (
                "__import__('os').system('calc')",
                "rm -rf /",
                "play a video",
                "eval('1+1')",
            ):
                res = svc.process_text(dangerous)
                self.assertIn(
                    res.status,
                    {CommandResultStatus.UNKNOWN_COMMAND, CommandResultStatus.NOT_IMPLEMENTED},
                )
            mock_sub.assert_not_called()
            mock_sys.assert_not_called()

    def test_raw_user_input_not_logged(self) -> None:
        stream = StringIO()
        handler = logging.StreamHandler(stream)
        self.app._logger.addHandler(handler)
        secret_cmd = "ram SECRET_PHRASE_XYZ"
        self.app.command_service.process_text(secret_cmd)
        self.assertNotIn("SECRET_PHRASE_XYZ", stream.getvalue())


if __name__ == "__main__":
    unittest.main()
