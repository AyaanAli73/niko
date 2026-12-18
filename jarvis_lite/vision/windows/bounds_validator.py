"""Physical screen bounding rectangle validation preserving negative multi-monitor coordinates."""

from __future__ import annotations

import math
from typing import Any

from jarvis_lite.vision.models import PhysicalBounds


def validate_physical_bounds(raw_rect: Any) -> PhysicalBounds | None:
    """Convert a Win32 RECT or (left, top, right, bottom) into PhysicalBounds, rejecting invalid ones."""
    if raw_rect is None:
        return None
    try:
        if hasattr(raw_rect, "left") and hasattr(raw_rect, "right"):
            left_f = float(raw_rect.left)
            top_f = float(raw_rect.top)
            right_f = float(raw_rect.right)
            bottom_f = float(raw_rect.bottom)
        elif isinstance(raw_rect, (tuple, list)) and len(raw_rect) == 4:
            left_f, top_f, right_f, bottom_f = (float(v) for v in raw_rect)
        else:
            return None
    except (TypeError, ValueError):
        return None

    if not all(math.isfinite(v) for v in (left_f, top_f, right_f, bottom_f)):
        return None
    left_i = int(round(left_f))
    top_i = int(round(top_f))
    right_i = int(round(right_f))
    bottom_i = int(round(bottom_f))
    if right_i <= left_i or bottom_i <= top_i:
        return None
    bounds = PhysicalBounds(
        left=left_i,
        top=top_i,
        right=right_i,
        bottom=bottom_i,
        coordinate_space="physical_screen_pixels",
    )
    return bounds if bounds.is_valid() else None
