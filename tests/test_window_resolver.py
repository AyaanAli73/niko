"""Unit tests for WindowTargetResolver (single, multiple, ambiguous close, selection ID)."""

from __future__ import annotations

import unittest

from jarvis_lite.tools.application_registry.registry import ApplicationRegistry
from jarvis_lite.tools.application_registry.resolver import ApplicationResolver
from jarvis_lite.tools.window_management.discovery import WindowDiscoveryService
from jarvis_lite.tools.window_management.models import WindowOperation
from jarvis_lite.tools.window_management.monitors import MonitorDiscoveryService
from jarvis_lite.tools.window_management.resolver import WindowTargetResolver
from jarvis_lite.tools.windows_native.monitor_api import NativeMonitorRecord
from jarvis_lite.tools.windows_native.window_api import NativeWindowRecord


class TestWindowResolver(unittest.TestCase):
    def _make_resolver(self, fg_hwnd: int = 0) -> WindowTargetResolver:
        reg = ApplicationRegistry()
        records = [
            NativeWindowRecord(101, 3001, "C1", "Chrome_WidgetWin_1", True, False, False, False, (0, 0, 800, 600), 0, False, True, True),
            NativeWindowRecord(102, 3001, "C2", "Chrome_WidgetWin_1", True, False, True, False, (0, 0, 1920, 1040), 0, False, True, True),
        ]
        disc = WindowDiscoveryService(
            app_registry=reg,
            monitor_service=MonitorDiscoveryService(
                monitor_enum_fn=lambda: [NativeMonitorRecord(1, "D1", True, (0, 0, 1920, 1080), (0, 0, 1920, 1040))],
                monitor_for_hwnd_fn=lambda _h: 1,
            ),
            enum_windows_fn=lambda: records,
            foreground_hwnd_fn=lambda: fg_hwnd,
            proc_info_fn=lambda _pid: ("chrome.exe", 50.0),
        )
        return WindowTargetResolver(discovery=disc, app_resolver=ApplicationResolver(reg))

    def test_multiple_windows_close_always_ambiguous(self) -> None:
        res = self._make_resolver(fg_hwnd=101).resolve("chrome", operation=WindowOperation.CLOSE)
        self.assertFalse(res.resolved)
        self.assertEqual(res.error_code, "TARGET_AMBIGUOUS")
        self.assertEqual(len(res.candidates), 2)

    def test_multiple_windows_focus_uses_foreground_or_selection_id(self) -> None:
        resolver = self._make_resolver(fg_hwnd=102)
        res = resolver.resolve("chrome", operation=WindowOperation.MINIMIZE)
        self.assertTrue(res.resolved)
        self.assertEqual(res.window.native_handle, 102)

        res_sel = resolver.resolve("W1", operation=WindowOperation.CLOSE)
        self.assertTrue(res_sel.resolved)
        self.assertEqual(res_sel.window.native_handle, 101)


if __name__ == "__main__":
    unittest.main()
