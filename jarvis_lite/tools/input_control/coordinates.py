"""Monitor-aware coordinate validation, window-relative mapping, and corner fail-safe."""

from __future__ import annotations

from jarvis_lite.tools.input_control.errors import InputValidationError
from jarvis_lite.tools.window_management.models import MonitorInfo


def point_in_monitors(x: int, y: int, monitors: list[MonitorInfo]) -> MonitorInfo | None:
    """Return the MonitorInfo containing (x, y), or None if in a monitor gap/offscreen."""
    for mon in monitors:
        b = mon.bounds
        if b.left <= x < b.right and b.top <= y < b.bottom:
            return mon
    return None


def validate_desktop_point(
    x: int,
    y: int,
    monitors: list[MonitorInfo],
    *,
    failsafe_enabled: bool = True,
    corner_size_px: int = 4,
) -> MonitorInfo:
    """Validate that (x, y) are integers inside a connected monitor and outside fail-safe corner."""
    if not isinstance(x, int) or isinstance(x, bool) or not isinstance(y, int) or isinstance(y, bool):
        raise InputValidationError("Coordinates must be integers.", "INVALID_COORDINATES")
    if not monitors:
        raise InputValidationError("No active display monitors detected.", "NO_MONITORS")

    mon = point_in_monitors(x, y, monitors)
    if mon is None:
        raise InputValidationError(
            f"Coordinates ({x}, {y}) lie outside active monitor boundaries or inside a monitor gap.",
            "COORDINATES_OUT_OF_BOUNDS",
        )

    if failsafe_enabled and is_in_failsafe_corner(x, y, monitors, corner_size_px=corner_size_px):
        raise InputValidationError(
            f"Target ({x}, {y}) is inside the emergency-stop corner region.",
            "FAILSAFE_CORNER_TARGET",
        )
    return mon


def is_in_failsafe_corner(
    x: int,
    y: int,
    monitors: list[MonitorInfo],
    *,
    corner_size_px: int = 4,
) -> bool:
    """Check whether (x, y) is in the top-left corner of the primary monitor."""
    if not monitors:
        return False
    primary = next((m for m in monitors if m.is_primary), monitors[0])
    b = primary.bounds
    return b.left <= x < b.left + corner_size_px and b.top <= y < b.top + corner_size_px


def window_client_to_screen(
    rel_x: int,
    rel_y: int,
    client_origin_x: int,
    client_origin_y: int,
) -> tuple[int, int]:
    """Convert window-client relative coordinates into Win32 desktop coordinates."""
    if (
        not isinstance(rel_x, int)
        or isinstance(rel_x, bool)
        or not isinstance(rel_y, int)
        or isinstance(rel_y, bool)
    ):
        raise InputValidationError("Window-relative coordinates must be integers.", "INVALID_COORDINATES")
    return client_origin_x + rel_x, client_origin_y + rel_y
