"""Unit tests for temporary in-memory SessionManager."""

from __future__ import annotations

import unittest

from jarvis_lite.session.manager import SessionManager


class TestSessionManager(unittest.TestCase):
    def test_session_counters_and_exit_state(self) -> None:
        mgr = SessionManager(language="hinglish")
        self.assertTrue(mgr.session_id)
        mgr.record_result("system.memory", "SUCCESS")
        mgr.record_result(None, "UNKNOWN_COMMAND")
        summary = mgr.get_summary()
        self.assertEqual(summary["total_commands"], 2)
        self.assertEqual(summary["success_count"], 1)
        self.assertEqual(summary["failed_count"], 1)
        self.assertFalse(summary["exit_requested"])

        mgr.request_exit()
        self.assertTrue(mgr.state.exit_requested)


if __name__ == "__main__":
    unittest.main()
