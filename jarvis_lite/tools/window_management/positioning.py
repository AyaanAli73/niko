"""Monitor work-area-aware window positioning and placement preset calculations."""

from __future__ import annotations

from jarvis_lite.tools.window_management.models import (
    MonitorInfo,
    PlacementPreset,
    WindowBounds,
)


def calculate_preset_bounds(
    preset: PlacementPreset,
    work_area: WindowBounds,
    current_bounds: WindowBounds | None = None,
) -> WindowBounds:
    """Compute exact target bounds within monitor work_area for a placement preset."""
    left = work_area.left
    top = work_area.top
    w = work_area.width
    h = work_area.height
    half_w = w // 2
    half_h = h // 2

    if preset == PlacementPreset.LEFT_HALF:
        return WindowBounds(left=left, top=top, right=left + half_w, bottom=top + h)
    if preset == PlacementPreset.RIGHT_HALF:
        return WindowBounds(left=left + half_w, top=top, right=left + w, bottom=top + h)
    if preset == PlacementPreset.TOP_LEFT:
        return WindowBounds(left=left, top=top, right=left + half_w, bottom=top + half_h)
    if preset == PlacementPreset.TOP_RIGHT:
        return WindowBounds(left=left + half_w, top=top, right=left + w, bottom=top + half_h)
    if preset == PlacementPreset.BOTTOM_LEFT:
        return WindowBounds(left=left, top=top + half_h, right=left + half_w, bottom=top + h)
    if preset == PlacementPreset.BOTTOM_RIGHT:
        return WindowBounds(left=left + half_w, top=top + half_h, right=left + w, bottom=top + h)

    # CENTER: preserve current size (clamped to work area) or use 70% of work area
    if current_bounds is not None and current_bounds.width > 0 and current_bounds.height > 0:
        target_w = min(current_bounds.width, w)
        target_h = min(current_bounds.height, h)
    else:
        target_w = int(w * 0.7)
        target_h = int(h * 0.7)

    cx = left + (w - target_w) // 2
    cy = top + (h - target_h) // 2
    return WindowBounds(left=cx, top=cy, right=cx + target_w, bottom=cy + target_h)


def calculate_monitor_transfer_bounds(
    current_bounds: WindowBounds,
    dest_monitor: MonitorInfo,
) -> WindowBounds:
    """Compute accessible bounds on dest_monitor while preserving window size where possible."""
    wa = dest_monitor.work_area
    target_w = min(max(200, current_bounds.width), wa.width)
    target_h = min(max(150, current_bounds.height), wa.height)
    new_left = wa.left + max(0, (wa.width - target_w) // 2)
    new_top = wa.top + max(0, (wa.height - target_h) // 2)
    return WindowBounds(
        left=new_left,
        top=new_top,
        right=new_left + target_w,
        bottom=new_top + target_h,
    )


def bounds_within_tolerance(
    observed: WindowBounds,
    expected: WindowBounds,
    *,
    tolerance_px: int = 24,
) -> bool:
    """Check whether observed bounds match expected bounds within Win32 frame/DPI tolerance."""
    return (
        abs(observed.left - expected.left) <= tolerance_px
        and abs(observed.top - expected.top) <= tolerance_px
        and abs(observed.width - expected.width) <= tolerance_px
        and abs(observed.height - expected.height) <= tolerance_px
    )
