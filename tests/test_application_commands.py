"""Tests for English, Hindi, and Hinglish application command engine integration."""

from __future__ import annotations

import json
import unittest
from unittest.mock import patch

from jarvis_lite.commands.models import CommandResultStatus
from jarvis_lite.core.application import JarvisApplication
from jarvis_lite.tools.application_registry.models import (
    ApplicationLaunchResult,
    ApplicationLaunchStatus,
)


class TestApplicationCommands(unittest.TestCase):
    def setUp(self) -> None:
        self.app = JarvisApplication()
        self.app.initialize()

    def tearDown(self) -> None:
        self.app.shutdown()

    def test_english_hindi_hinglish_open_commands_route_to_apps_open(self) -> None:
        fake_res = ApplicationLaunchResult(
            request_id="req-1",
            app_id="google_chrome",
            display_name="Google Chrome",
            status=ApplicationLaunchStatus.DRY_RUN_VALID,
            dry_run=True,
            message="Dry-run valid.",
        )
        for phrase in (
            "open chrome --dry-run",
            "chrome kholo --dry-run",
            "chrome chalu karo --dry-run",
            "क्रोम खोलो --dry-run",
            "browser kholo --dry-run",
        ):
            with patch(
                "jarvis_lite.tools.apps.ApplicationToolService.open",
                return_value=fake_res,
            ) as mock_open:
                res = self.app.command_service.process_text(phrase)
            self.assertEqual(res.command_id, "apps.open", f"Failed for: {phrase}")
            self.assertEqual(res.status, CommandResultStatus.SUCCESS)
            mock_open.assert_called_once()
            json.dumps(res.to_json_envelope())

    def test_apps_list_and_status_and_unknown_app(self) -> None:
        res_list = self.app.command_service.process_text("apps --supported")
        self.assertEqual(res_list.command_id, "apps.list")
        self.assertEqual(res_list.status, CommandResultStatus.SUCCESS)

        res_info = self.app.command_service.process_text("app info notepad")
        self.assertEqual(res_info.command_id, "apps.info")

        res_unk = self.app.command_service.process_text("open unknown_application")
        self.assertEqual(res_unk.status, CommandResultStatus.UNKNOWN_COMMAND)


if __name__ == "__main__":
    unittest.main()
