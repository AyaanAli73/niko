"""Unit tests for WindowDiscoveryService and temporary W-ID selection."""

from __future__ import annotations

import unittest

from jarvis_lite.tools.application_registry.registry import ApplicationRegistry
from jarvis_lite.tools.window_management.discovery import WindowDiscoveryService
from jarvis_lite.tools.window_management.models import WindowState
from jarvis_lite.tools.window_management.monitors import MonitorDiscoveryService
from jarvis_lite.tools.windows_native.monitor_api import NativeMonitorRecord
from jarvis_lite.tools.windows_native.window_api import NativeWindowRecord


def _mon() -> NativeMonitorRecord:
    return NativeMonitorRecord(10, "DISPLAY1", True, (0, 0, 1920, 1080), (0, 0, 1920, 1040), 96, 96)


def _win(hwnd: int, pid: int, cls: str = "Chrome_WidgetWin_1", *, visible: bool = True, minimized: bool = False, maximized: bool = False, cloaked: bool = False) -> NativeWindowRecord:
    return NativeWindowRecord(
        hwnd=hwnd,
        pid=pid,
        title="Window",
        class_name=cls,
        visible=visible,
        minimized=minimized,
        maximized=maximized,
        cloaked=cloaked,
        rect=(100, 100, 900, 700),
        owner_hwnd=0,
        is_tool_window=False,
        is_resizable=True,
        is_maximizable=True,
    )


class TestWindowDiscovery(unittest.TestCase):
    def test_discovery_filters_hidden_cloaked_and_protects_shell(self) -> None:
        now = 100.0
        records = [
            _win(1, 2001, "Chrome_WidgetWin_1", maximized=True),
            _win(2, 2002, "Notepad", minimized=True),
            _win(3, 2003, "Chrome_WidgetWin_1", visible=False),
            _win(4, 2004, "Chrome_WidgetWin_1", cloaked=True),
            _win(5, 2005, "Shell_TrayWnd"),
        ]
        procs = {
            2001: ("chrome.exe", 10.0),
            2002: ("Notepad.exe", 11.0),
            2005: ("explorer.exe", 1.0),
        }
        svc = WindowDiscoveryService(
            app_registry=ApplicationRegistry(),
            monitor_service=MonitorDiscoveryService(
                monitor_enum_fn=lambda: [_mon()],
                monitor_for_hwnd_fn=lambda _h: 10,
            ),
            enum_windows_fn=lambda: records,
            foreground_hwnd_fn=lambda: 1,
            proc_info_fn=lambda pid: procs.get(pid, (None, None)),
            selection_ttl_seconds=30.0,
            clock_fn=lambda: now,
        )
        wins = svc.enumerate_windows()
        self.assertEqual(len(wins), 3)
        self.assertEqual(wins[0].window_id, "W1")
        self.assertEqual(wins[0].app_id, "google_chrome")
        self.assertEqual(wins[0].state, WindowState.MAXIMIZED)
        self.assertTrue(wins[0].foreground)
        self.assertEqual(wins[1].state, WindowState.MINIMIZED)
        self.assertFalse(wins[2].manageable)  # Shell_TrayWnd protected

        # Selection expiry
        w1, err1 = svc.get_by_selection_id("W1")
        self.assertIsNotNone(w1)
        self.assertIsNone(err1)
        now = 200.0
        _, err2 = svc.get_by_selection_id("W1")
        self.assertEqual(err2, "SELECTION_EXPIRED")


if __name__ == "__main__":
    unittest.main()
