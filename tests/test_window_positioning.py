"""Unit tests for work-area placement presets and multi-monitor positioning."""

from __future__ import annotations

import unittest

from jarvis_lite.tools.window_management.models import (
    MonitorInfo,
    PlacementPreset,
    WindowBounds,
)
from jarvis_lite.tools.window_management.positioning import (
    bounds_within_tolerance,
    calculate_monitor_transfer_bounds,
    calculate_preset_bounds,
)


class TestWindowPositioning(unittest.TestCase):
    def test_left_right_and_center_respect_work_area(self) -> None:
        work = WindowBounds(0, 0, 1920, 1040)
        left_b = calculate_preset_bounds(PlacementPreset.LEFT_HALF, work)
        right_b = calculate_preset_bounds(PlacementPreset.RIGHT_HALF, work)
        self.assertEqual((left_b.left, left_b.top, left_b.width, left_b.height), (0, 0, 960, 1040))
        self.assertEqual((right_b.left, right_b.top, right_b.width, right_b.height), (960, 0, 960, 1040))

        ctr_b = calculate_preset_bounds(PlacementPreset.CENTER, work, WindowBounds(0, 0, 800, 600))
        self.assertEqual((ctr_b.left, ctr_b.top, ctr_b.width, ctr_b.height), (560, 220, 800, 600))

    def test_negative_monitor_transfer_and_tolerance(self) -> None:
        left_mon = MonitorInfo(
            monitor_id="M2",
            index=2,
            hmonitor=2,
            is_primary=False,
            bounds=WindowBounds(-1920, 0, 0, 1080),
            work_area=WindowBounds(-1920, 0, 0, 1040),
        )
        moved = calculate_monitor_transfer_bounds(WindowBounds(100, 100, 900, 700), left_mon)
        self.assertTrue(moved.left < 0)
        self.assertTrue(bounds_within_tolerance(moved, WindowBounds(moved.left + 8, moved.top, moved.right + 8, moved.bottom)))


if __name__ == "__main__":
    unittest.main()
