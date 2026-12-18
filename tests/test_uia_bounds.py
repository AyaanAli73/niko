"""Tests for Part 8.1 physical bounding rectangle validation & negative coordinates."""

from __future__ import annotations

from jarvis_lite.vision.windows.bounds_validator import validate_physical_bounds


def test_bounds_validator_handles_multi_monitor_negative_and_rejects_invalid() -> None:
    neg = validate_physical_bounds((-1920, -100, -100, 900))
    assert neg is not None
    assert neg.width == 1820
    assert neg.height == 1000
    assert neg.coordinate_space == "physical_screen_pixels"

    assert validate_physical_bounds(None) is None
    assert validate_physical_bounds((100, 100, 100, 200)) is None  # zero width
    assert validate_physical_bounds((200, 100, 100, 200)) is None  # inverted
    assert validate_physical_bounds((float("nan"), 0, 100, 100)) is None
    assert validate_physical_bounds((0, 0, float("inf"), 100)) is None
