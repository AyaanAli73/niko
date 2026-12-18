"""Unit tests for MonitorDiscoveryService."""

from __future__ import annotations

import unittest

from jarvis_lite.tools.window_management.monitors import MonitorDiscoveryService
from jarvis_lite.tools.windows_native.monitor_api import NativeMonitorRecord


class TestMonitorDiscovery(unittest.TestCase):
    def test_primary_and_multi_monitor_ordering(self) -> None:
        raw = [
            NativeMonitorRecord(20, "D2", False, (-1920, 0, 0, 1080), (-1920, 0, 0, 1040), 96, 96),
            NativeMonitorRecord(10, "D1", True, (0, 0, 1920, 1080), (0, 0, 1920, 1040), 120, 120),
        ]
        svc = MonitorDiscoveryService(
            monitor_enum_fn=lambda: raw,
            monitor_for_hwnd_fn=lambda _h: 20,
        )
        mons = svc.list_monitors()
        self.assertEqual(len(mons), 2)
        self.assertEqual(mons[0].monitor_id, "M1")
        self.assertTrue(mons[0].is_primary)
        self.assertEqual(mons[1].monitor_id, "M2")
        self.assertEqual(svc.resolve_monitor("2").hmonitor, 20)
        self.assertEqual(svc.find_monitor_for_hwnd(999).monitor_id, "M2")


if __name__ == "__main__":
    unittest.main()
