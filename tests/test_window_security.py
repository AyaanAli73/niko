"""Security regression tests for window management boundaries."""

from __future__ import annotations

import logging
import unittest
from io import StringIO
from unittest.mock import patch

from jarvis_lite.commands.models import CommandResultStatus
from jarvis_lite.core.application import JarvisApplication


class TestWindowSecurity(unittest.TestCase):
    def setUp(self) -> None:
        self.app = JarvisApplication()
        self.app.initialize()

    def tearDown(self) -> None:
        self.app.shutdown()

    def test_negated_compound_and_unrelated_confirmations_do_not_mutate(self) -> None:
        with patch("jarvis_lite.tools.windows_native.window_api.win32_window_api.show_window") as m_show, patch(
            "jarvis_lite.tools.windows_native.window_api.win32_window_api.set_foreground"
        ) as m_fg, patch(
            "jarvis_lite.tools.windows_native.window_api.win32_window_api.set_window_pos"
        ) as m_pos, patch(
            "jarvis_lite.tools.windows_native.window_api.win32_window_api.post_close"
        ) as m_close, patch("psutil.Process.kill") as m_kill, patch("psutil.Process.terminate") as m_term:
            for payload in (
                "Don't close Chrome",
                "Do not minimize Notepad",
                "Chrome mat band karo",
                "Notepad minimize mat karna",
                "क्रोम मत बंद करो",
                "Open Chrome and maximize it",
                "Minimize Chrome and close Notepad",
                "Close VS Code and shut down Windows",
                "Move Chrome and search YouTube",
                "yes",  # Unrelated yes with no pending confirmation
            ):
                res = self.app.command_service.process_text(payload)
                self.assertEqual(res.status, CommandResultStatus.INVALID_INPUT, f"Unexpected status for {payload}")

            m_show.assert_not_called()
            m_fg.assert_not_called()
            m_pos.assert_not_called()
            m_close.assert_not_called()
            m_kill.assert_not_called()
            m_term.assert_not_called()

    def test_private_window_titles_excluded_from_logs(self) -> None:
        stream = StringIO()
        handler = logging.StreamHandler(stream)
        self.app._logger.addHandler(handler)
        self.app.command_service.process_text("windows")
        self.assertNotIn("PRIVATE_TITLE", stream.getvalue())


if __name__ == "__main__":
    unittest.main()
