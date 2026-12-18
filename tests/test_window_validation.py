"""Unit tests for window validation, protected windows, stale handles, and bounds."""

from __future__ import annotations

import unittest

from jarvis_lite.tools.window_management.errors import WindowValidationError
from jarvis_lite.tools.window_management.models import TargetIdentitySnapshot
from jarvis_lite.tools.window_management.validation import (
    is_protected_window,
    revalidate_target_identity,
    validate_move_coordinates,
    validate_resize_dimensions,
)


class TestWindowValidation(unittest.TestCase):
    def test_protected_windows_and_coords(self) -> None:
        self.assertTrue(is_protected_window("Shell_TrayWnd"))
        self.assertTrue(is_protected_window("AnyClass", "consent.exe"))
        self.assertFalse(is_protected_window("Notepad", "Notepad.exe"))

        self.assertEqual(validate_move_coordinates(-1920, 100), (-1920, 100))
        with self.assertRaises(WindowValidationError):
            validate_resize_dimensions(0, 500)
        with self.assertRaises(WindowValidationError):
            validate_resize_dimensions(800, -100)

    def test_stale_handle_and_pid_reuse_rejected(self) -> None:
        snap = TargetIdentitySnapshot(
            native_handle=555,
            process_id=4000,
            process_creation_time=100.0,
            app_id="notepad",
            window_class="Notepad",
            observed_monotonic=10.0,
        )
        # Missing HWND
        with self.assertRaises(WindowValidationError):
            revalidate_target_identity(snap, is_window_fn=lambda _: False, get_pid_fn=lambda _: 4000)
        # Changed PID
        with self.assertRaises(WindowValidationError):
            revalidate_target_identity(snap, is_window_fn=lambda _: True, get_pid_fn=lambda _: 9999)
        # Changed process creation time (PID reuse)
        with self.assertRaises(WindowValidationError):
            revalidate_target_identity(
                snap,
                is_window_fn=lambda _: True,
                get_pid_fn=lambda _: 4000,
                get_proc_create_fn=lambda _: 999.0,
            )


if __name__ == "__main__":
    unittest.main()
