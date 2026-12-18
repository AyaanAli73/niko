"""Tests for CLI entry point (`python -m jarvis_lite` and `scripts.jarvis_cli`)."""

from __future__ import annotations

import json
import unittest
from io import StringIO

from jarvis_lite.interface.cli import main as cli_main
from jarvis_lite.project_info import VERSION


class TestCLI(unittest.TestCase):
    def test_version_and_help(self) -> None:
        out = StringIO()
        code = cli_main(["--version"], output_stream=out)
        self.assertEqual(code, 0)
        self.assertIn(VERSION, out.getvalue())

    def test_oneshot_json_output(self) -> None:
        out = StringIO()
        code = cli_main(["--command", "ram", "--json"], output_stream=out)
        self.assertEqual(code, 0)
        parsed = json.loads(out.getvalue())
        self.assertEqual(parsed["command_id"], "system.memory")
        self.assertIn(parsed["status"], {"SUCCESS", "WARNING"})

    def test_oneshot_unknown_and_future_return_exit_1(self) -> None:
        out1 = StringIO()
        self.assertEqual(cli_main(["--command", "unknown xyz", "--no-color"], output_stream=out1), 1)

        out2 = StringIO()
        self.assertEqual(cli_main(["--command", "play a video", "--no-color"], output_stream=out2), 1)

    def test_json_without_command_returns_exit_2(self) -> None:
        self.assertEqual(cli_main(["--json"]), 2)

    def test_list_commands(self) -> None:
        out = StringIO()
        code = cli_main(["--list-commands"], output_stream=out)
        self.assertEqual(code, 0)
        self.assertIn("system.memory", out.getvalue())


if __name__ == "__main__":
    unittest.main()
