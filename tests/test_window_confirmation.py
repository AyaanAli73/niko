"""Unit tests for single-use, target-bound, expiring ConfirmationManager."""

from __future__ import annotations

import unittest

from jarvis_lite.tools.window_management.confirmation import ConfirmationManager
from jarvis_lite.tools.window_management.errors import WindowConfirmationError
from jarvis_lite.tools.window_management.models import (
    TargetIdentitySnapshot,
    WindowOperation,
)


class TestWindowConfirmation(unittest.TestCase):
    def _snap(self, hwnd: int = 100) -> TargetIdentitySnapshot:
        return TargetIdentitySnapshot(hwnd, 500, 10.0, "notepad", "Notepad", 1.0)

    def test_single_use_expiry_rejection_and_target_binding(self) -> None:
        now = 100.0
        mgr = ConfirmationManager(ttl_seconds=30.0, clock_fn=lambda: now)
        p = mgr.create_pending(
            session_id="s1",
            operation=WindowOperation.CLOSE,
            identity=self._snap(100),
            app_id="notepad",
            display_name="Notepad",
            target_reference="W1",
            reason="Unsaved work",
        )
        # Wrong target rejected
        with self.assertRaises(WindowConfirmationError):
            mgr.consume_approval(confirmation_id=p.confirmation_id, session_id="s1", expected_hwnd=999)

        # Valid consumption succeeds once
        consumed = mgr.consume_approval(confirmation_id=p.confirmation_id, session_id="s1", expected_hwnd=100)
        self.assertTrue(consumed.consumed)

        # Replay fails
        with self.assertRaises(WindowConfirmationError):
            mgr.consume_approval(confirmation_id=p.confirmation_id, session_id="s1", expected_hwnd=100)

        # Expiry fails
        p2 = mgr.create_pending(
            session_id="s1",
            operation=WindowOperation.CLOSE,
            identity=self._snap(101),
            app_id="notepad",
            display_name="Notepad",
            target_reference="W1",
            reason="Unsaved work",
        )
        now = 200.0
        with self.assertRaises(WindowConfirmationError):
            mgr.consume_approval(confirmation_id=p2.confirmation_id, session_id="s1", expected_hwnd=101)


if __name__ == "__main__":
    unittest.main()
