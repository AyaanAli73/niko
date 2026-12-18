"""Viewport CSS bounding box validation (kept strictly separate from Windows physical pixels)."""

from __future__ import annotations

import math
from typing import Any

from jarvis_lite.vision.browser.models import ViewportBounds


def validate_viewport_bounds(
    raw_rect: dict[str, Any] | None,
    *,
    viewport_width: int,
    viewport_height: int,
) -> ViewportBounds | None:
    if not isinstance(raw_rect, dict):
        return None
    try:
        x = float(raw_rect["x"])
        y = float(raw_rect["y"])
        w = float(raw_rect["width"])
        h = float(raw_rect["height"])
    except (KeyError, TypeError, ValueError):
        return None

    if not all(math.isfinite(v) for v in (x, y, w, h)) or w <= 0.0 or h <= 0.0:
        return None

    intersects = (
        viewport_width > 0
        and viewport_height > 0
        and (x + w) > 0.0
        and (y + h) > 0.0
        and x < float(viewport_width)
        and y < float(viewport_height)
    )
    return ViewportBounds(
        x=round(x, 2),
        y=round(y, 2),
        width=round(w, 2),
        height=round(h, 2),
        viewport_width=int(viewport_width),
        viewport_height=int(viewport_height),
        intersects_viewport=intersects,
        coordinate_space="viewport_css_pixels",
    )
