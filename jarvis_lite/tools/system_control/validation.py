"""Strict validation helpers for volume, brightness, and step values."""

from __future__ import annotations

import math
from typing import Any

from jarvis_lite.tools.system_control.errors import SystemValidationError


def parse_finite_number(value: Any, *, field_name: str = "percentage") -> float:
    """Parse numeric input while strictly rejecting bool, NaN, Inf, and non-numeric input."""
    if isinstance(value, bool) or value is None:
        raise SystemValidationError(
            f"Invalid {field_name}: boolean or missing value is not allowed.",
            "INVALID_ARGUMENT",
        )
    if isinstance(value, (int, float)):
        num = float(value)
    elif isinstance(value, str):
        cleaned = value.strip().rstrip("%").strip()
        if not cleaned or cleaned.lower() in {"nan", "inf", "+inf", "-inf", "infinity"}:
            raise SystemValidationError(
                f"Invalid {field_name}: '{value}' is not a valid finite percentage.",
                "INVALID_ARGUMENT",
            )
        try:
            num = float(cleaned)
        except ValueError as exc:
            raise SystemValidationError(
                f"Invalid {field_name}: '{value}' is not a numeric value.",
                "INVALID_ARGUMENT",
            ) from exc
    else:
        raise SystemValidationError(
            f"Invalid {field_name}: expected a numeric percentage.",
            "INVALID_ARGUMENT",
        )

    if not math.isfinite(num):
        raise SystemValidationError(
            f"Invalid {field_name}: NaN and Infinity are not allowed.",
            "INVALID_ARGUMENT",
        )
    return num


def _normalize_clean_number(num: float) -> int | float:
    rounded = round(num, 2)
    return int(rounded) if rounded.is_integer() else rounded


def validate_volume_percent(
    value: Any,
    *,
    min_percent: int = 0,
    max_percent: int = 100,
) -> int | float:
    num = parse_finite_number(value, field_name="volume")
    if num < min_percent or num > max_percent:
        raise SystemValidationError(
            f"Volume percentage ({num}) must be between {min_percent} and {max_percent}.",
            "INVALID_VOLUME_RANGE",
        )
    return _normalize_clean_number(num)


def validate_step_percent(
    value: Any,
    *,
    default_step: int = 10,
    min_step: int = 1,
    max_step: int = 50,
) -> int | float:
    if value is None:
        return int(default_step)
    num = parse_finite_number(value, field_name="step")
    if num < min_step or num > max_step:
        raise SystemValidationError(
            f"Adjustment step ({num}) must be between {min_step} and {max_step} percentage points.",
            "INVALID_STEP_RANGE",
        )
    return _normalize_clean_number(num)


def validate_brightness_percent(
    value: Any,
    *,
    min_percent: int = 10,
    max_percent: int = 100,
) -> int:
    num = parse_finite_number(value, field_name="brightness")
    if num < 0 or num > 100:
        raise SystemValidationError(
            f"Brightness ({num}) must be between 0 and 100.",
            "INVALID_BRIGHTNESS_RANGE",
        )
    rounded = int(round(num))
    if rounded < min_percent or rounded > max_percent:
        raise SystemValidationError(
            f"Brightness ({rounded}%) violates configured safety limits ({min_percent}%..{max_percent}%).",
            "BRIGHTNESS_SAFETY_LIMIT",
        )
    return rounded


def nearest_supported_brightness_level(
    target_percent: int,
    supported_levels: tuple[int, ...] | None,
    *,
    min_percent: int = 10,
    max_percent: int = 100,
) -> int:
    """Snap target to the nearest discrete supported hardware level within safe bounds."""
    if not supported_levels:
        return target_percent
    eligible = [lvl for lvl in supported_levels if min_percent <= lvl <= max_percent]
    pool = eligible or list(supported_levels)
    return min(pool, key=lambda lvl: (abs(lvl - target_percent), lvl))
