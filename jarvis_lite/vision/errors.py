"""Structured error codes and exception type for Part 8.1 screen observation."""

from __future__ import annotations

UIA_ERROR_CODES = frozenset(
    {
        "OBSERVATION_DISABLED",
        "PERMISSION_DENIED",
        "NO_FOREGROUND_WINDOW",
        "PROTECTED_TARGET",
        "TARGET_CHANGED",
        "TARGET_UNAVAILABLE",
        "UIA_UNAVAILABLE",
        "PROVIDER_UNRESPONSIVE",
        "ELEMENT_NOT_AVAILABLE",
        "REFERENCE_EXPIRED",
        "REFERENCE_AMBIGUOUS",
        "RESOURCE_BLOCKED",
        "TIMEOUT",
        "CANCELLED",
        "CLEANUP_UNVERIFIED",
        "FAILED",
    }
)


class VisionObservationError(Exception):
    """Explicit typed failure raised by screen observation & UIA subsystems."""

    def __init__(self, code: str, message: str) -> None:
        self.code = code if code in UIA_ERROR_CODES else "FAILED"
        self.message = message
        super().__init__(f"[{self.code}] {message}")
