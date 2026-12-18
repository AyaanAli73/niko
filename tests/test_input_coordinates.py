"""Unit tests for monitor-aware coordinates, client mapping, and corner fail-safe."""

from __future__ import annotations

import pytest

from jarvis_lite.tools.input_control.coordinates import (
    is_in_failsafe_corner,
    point_in_monitors,
    validate_desktop_point,
    window_client_to_screen,
)
from jarvis_lite.tools.input_control.errors import InputValidationError
from jarvis_lite.tools.window_management.models import MonitorInfo, WindowBounds


def _monitors() -> list[MonitorInfo]:
    primary = MonitorInfo(
        monitor_id="M1",
        index=1,
        hmonitor=1001,
        is_primary=True,
        bounds=WindowBounds(left=0, top=0, right=1920, bottom=1080),
        work_area=WindowBounds(left=0, top=0, right=1920, bottom=1040),
        dpi_x=96,
        dpi_y=96,
    )
    secondary = MonitorInfo(
        monitor_id="M2",
        index=2,
        hmonitor=1002,
        is_primary=False,
        bounds=WindowBounds(left=1920, top=0, right=3840, bottom=1080),
        work_area=WindowBounds(left=1920, top=0, right=3840, bottom=1040),
        dpi_x=120,
        dpi_y=120,
    )
    return [primary, secondary]


def test_point_in_monitors_multi_monitor_and_negative_coords() -> None:
    mons = _monitors()
    assert point_in_monitors(500, 300, mons).monitor_id == "M1"
    assert point_in_monitors(2000, 400, mons).monitor_id == "M2"
    assert point_in_monitors(5000, 300, mons) is None

    left_mon = MonitorInfo(
        monitor_id="M0",
        index=0,
        hmonitor=1000,
        is_primary=False,
        bounds=WindowBounds(left=-1280, top=0, right=0, bottom=720),
        work_area=WindowBounds(left=-1280, top=0, right=0, bottom=680),
        dpi_x=96,
        dpi_y=96,
    )
    assert point_in_monitors(-500, 200, [left_mon, mons[0]]).monitor_id == "M0"


def test_failsafe_corner_blocks_by_default_and_allows_when_disabled() -> None:
    mons = _monitors()
    assert is_in_failsafe_corner(0, 0, mons)
    assert is_in_failsafe_corner(3, 3, mons)
    assert not is_in_failsafe_corner(10, 10, mons)

    with pytest.raises(InputValidationError) as exc_info:
        validate_desktop_point(1, 1, mons, failsafe_enabled=True)
    assert exc_info.value.error_code == "FAILSAFE_CORNER_TARGET"

    assert validate_desktop_point(1, 1, mons, failsafe_enabled=False).monitor_id == "M1"


def test_out_of_bounds_and_non_int_coordinates_rejected() -> None:
    mons = _monitors()
    with pytest.raises(InputValidationError) as exc:
        validate_desktop_point(4000, 100, mons)
    assert exc.value.error_code == "COORDINATES_OUT_OF_BOUNDS"

    with pytest.raises(InputValidationError) as exc_bool:
        validate_desktop_point(True, 100, mons)  # type: ignore[arg-type]
    assert exc_bool.value.error_code == "INVALID_COORDINATES"


def test_window_client_to_screen_conversion() -> None:
    assert window_client_to_screen(25, 40, 100, 200) == (125, 240)
    with pytest.raises(InputValidationError):
        window_client_to_screen("25", 40, 100, 200)  # type: ignore[arg-type]
