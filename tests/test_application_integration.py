"""Integration tests combining CommandService, ApplicationToolService, and inspect CLI."""

from __future__ import annotations

import json
import unittest
from io import StringIO
from unittest.mock import patch

from jarvis_lite.core.application import JarvisApplication
from scripts.inspect_applications import main as inspect_main


class TestApplicationIntegration(unittest.TestCase):
    def test_inspect_applications_cli_json_and_list(self) -> None:
        with patch("sys.stdout", new_callable=StringIO) as buf:
            code = inspect_main(["--list-supported", "--json"])
            self.assertEqual(code, 0)
            parsed = json.loads(buf.getvalue())
            self.assertTrue(any(item["app_id"] == "notepad" for item in parsed))

    def test_command_service_dry_run_end_to_end_without_spawn(self) -> None:
        app = JarvisApplication()
        app.initialize()
        try:
            with patch("subprocess.Popen") as mock_popen:
                res = app.command_service.process_text("open notepad --dry-run")
            mock_popen.assert_not_called()
            self.assertEqual(res.command_id, "apps.open")
            self.assertTrue(res.data.get("dry_run") is True)
        finally:
            app.shutdown()


if __name__ == "__main__":
    unittest.main()
