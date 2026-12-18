"""Freshness, geometry, foreground/focus, and actionability validators (Part 8.4)."""

from __future__ import annotations

from typing import Any

from jarvis_lite.vision.models import PhysicalBounds
from jarvis_lite.vision.targeting.errors import ScreenTargetingError
from jarvis_lite.vision.targeting.models import SelectedTargetRecord


def validate_fresh_geometry(
    bounds: PhysicalBounds | dict[str, Any] | None,
    *,
    coordinate_space: str,
    window_bounds: PhysicalBounds | None = None,
    viewport_bounds: dict[str, Any] | None = None,
) -> tuple[int, int]:
    """Validate finite, positive geometry and containment; return safe center point."""
    if bounds is None:
        raise ScreenTargetingError("GEOMETRY_INVALID", "Target bounding rectangle is missing.")

    if isinstance(bounds, PhysicalBounds):
        if not bounds.is_valid():
            raise ScreenTargetingError("GEOMETRY_INVALID", "Target physical bounds are empty or inverted.")
        if window_bounds is not None and window_bounds.is_valid():
            if (
                bounds.right <= window_bounds.left
                or bounds.left >= window_bounds.right
                or bounds.bottom <= window_bounds.top
                or bounds.top >= window_bounds.bottom
            ):
                raise ScreenTargetingError(
                    "GEOMETRY_INVALID",
                    "Target bounds do not intersect the approved foreground window.",
                )
        cx = int((bounds.left + bounds.right) // 2)
        cy = int((bounds.top + bounds.bottom) // 2)
        return cx, cy

    # Dict / ViewportBounds CSS pixels
    left = float(bounds.get("left", 0.0))
    top = float(bounds.get("top", 0.0))
    width = float(bounds.get("width", 0.0))
    height = float(bounds.get("height", 0.0))
    if width <= 0.0 or height <= 0.0:
        raise ScreenTargetingError("GEOMETRY_INVALID", "Browser element viewport bounds have zero/negative size.")
    if coordinate_space == "viewport_css_pixels" and viewport_bounds is not None:
        vw = float(viewport_bounds.get("width", 0.0))
        vh = float(viewport_bounds.get("height", 0.0))
        if vw > 0.0 and vh > 0.0:
            if (left + width) <= 0.0 or (top + height) <= 0.0 or left >= vw or top >= vh:
                raise ScreenTargetingError(
                    "TARGET_OFFSCREEN",
                    "Browser target is outside the current viewport.",
                )
    return int(round(left + width / 2.0)), int(round(top + height / 2.0))


def validate_foreground_and_focus(
    record: SelectedTargetRecord,
    *,
    foreground_target: Any,
    require_foreground: bool = True,
) -> None:
    """Verify approved window exists, owns expected PID/HWND/fingerprint, and is foreground."""
    if not require_foreground:
        return
    if foreground_target is None or not getattr(foreground_target, "found", False):
        raise ScreenTargetingError("FOREGROUND_MISMATCH", "No active foreground window available.")
    if not getattr(foreground_target, "allowed", False):
        raise ScreenTargetingError(
            "PERMISSION_DENIED",
            getattr(foreground_target, "reason", "") or "Foreground window is a protected target.",
        )
    fg_hwnd = int(getattr(foreground_target, "hwnd", 0))
    fg_pid = int(getattr(foreground_target, "pid", 0))
    fg_fp = str(getattr(foreground_target, "identity_fingerprint", ""))

    if record.target_hwnd and fg_hwnd != record.target_hwnd:
        raise ScreenTargetingError(
            "FOREGROUND_MISMATCH",
            f"Foreground HWND changed ({record.target_hwnd} -> {fg_hwnd}); aborting interaction.",
        )
    if record.target_pid and fg_pid != record.target_pid:
        raise ScreenTargetingError(
            "FOREGROUND_MISMATCH",
            f"Foreground PID changed ({record.target_pid} -> {fg_pid}); aborting interaction.",
        )
    if record.target_identity_fingerprint and fg_fp and fg_fp != record.target_identity_fingerprint:
        raise ScreenTargetingError(
            "TARGET_CHANGED",
            "Window identity fingerprint changed since target selection.",
        )


def validate_actionability(
    *,
    enabled: bool | None,
    visible: bool | None,
    require_enabled: bool = True,
) -> None:
    """Verify current enabled & visible state before dispatching interaction."""
    if require_enabled and enabled is False:
        raise ScreenTargetingError("TARGET_DISABLED", "Target control is disabled.")
    if require_enabled and enabled is None:
        raise ScreenTargetingError("TARGET_UNSUPPORTED", "Target enabled state could not be verified.")
    if visible is False:
        raise ScreenTargetingError("TARGET_NOT_VISIBLE", "Target control is hidden or offscreen.")
