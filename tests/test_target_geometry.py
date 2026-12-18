"""Tests for Part 8.4 geometry validation, multi-monitor negatives, & window movement."""

from __future__ import annotations

import pytest

from jarvis_lite.vision.models import PhysicalBounds
from jarvis_lite.vision.targeting.errors import ScreenTargetingError
from jarvis_lite.vision.targeting.validators import validate_fresh_geometry
from scripts.screen_action_smoke_test import run_synthetic_action_smoke


def test_negative_multimonitor_coordinates_valid_and_offscreen_rejected() -> None:
    # Secondary monitor to the left of primary monitor can have negative X coordinates
    neg_win = PhysicalBounds(left=-1200, top=100, right=-400, bottom=700)
    neg_btn = PhysicalBounds(left=-1100, top=200, right=-1000, bottom=240)
    cx, cy = validate_fresh_geometry(
        neg_btn,
        coordinate_space="physical_screen_pixels",
        window_bounds=neg_win,
    )
    assert (cx, cy) == (-1050, 220)

    # Offscreen browser element rejected
    with pytest.raises(ScreenTargetingError) as exc_off:
        validate_fresh_geometry(
            {"left": 1400, "top": 200, "width": 80, "height": 30},
            coordinate_space="viewport_css_pixels",
            viewport_bounds={"width": 1280, "height": 720},
        )
    assert exc_off.value.code == "TARGET_OFFSCREEN"


def test_window_movement_refreshes_geometry_before_click() -> None:
    res = run_synthetic_action_smoke(move_before_click=True)
    assert res["status"] == "PASSED"
    assert res["geometry_refreshed"] is True
    # Moved button bounds: (340, 250, 420, 285) -> center (380, 267)
    assert res["click_coordinates"] == (380, 267)
