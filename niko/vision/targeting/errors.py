"""Structured error codes and exception type for Part 8.4 targeting & interaction."""

from __future__ import annotations

TARGETING_ERROR_CODES = frozenset(
    {
        "TARGET_NOT_FOUND",
        "TARGET_AMBIGUOUS",
        "TARGET_CHANGED",
        "TARGET_DISABLED",
        "TARGET_NOT_VISIBLE",
        "TARGET_OFFSCREEN",
        "TARGET_OBSTRUCTED",
        "TARGET_UNSUPPORTED",
        "OCR_ONLY_EXECUTION_BLOCKED",
        "FUZZY_EXECUTION_BLOCKED",
        "COORDINATE_FALLBACK_BLOCKED",
        "PERMISSION_DENIED",
        "FEATURE_DISABLED",
        "CONFIRMATION_REQUIRED",
        "CONFIRMATION_EXPIRED",
        "FOREGROUND_MISMATCH",
        "REFERENCE_EXPIRED",
        "GEOMETRY_INVALID",
        "HIT_TEST_FAILED",
        "TIMEOUT",
        "CANCELLED",
        "UNVERIFIED",
        "CLEANUP_FAILED",
        "FAILED",
    }
)


class ScreenTargetingError(Exception):
    """Typed failure raised by Part 8.4 target selection and interaction services."""

    def __init__(self, code: str, message: str) -> None:
        self.code = code if code in TARGETING_ERROR_CODES else "FAILED"
        self.message = message
        super().__init__(f"[{self.code}] {message}")
