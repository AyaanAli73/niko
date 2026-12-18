"""Structured error codes and exception type for Part 8.3 capture and OCR."""

from __future__ import annotations

OCR_ERROR_CODES = frozenset(
    {
        "CAPTURE_DISABLED",
        "CAPTURE_PERMISSION_DENIED",
        "PROTECTED_TARGET",
        "CAPTURE_SCOPE_UNVERIFIED",
        "TARGET_CHANGED",
        "REGION_INVALID",
        "WINDOW_NOT_VISIBLE",
        "CAPTURE_UNSUPPORTED",
        "IMAGE_TOO_LARGE",
        "IMAGE_INVALID",
        "OCR_DISABLED",
        "OCR_RUNTIME_MISSING",
        "OCR_LANGUAGE_MISSING",
        "OCR_ASSET_INVALID",
        "OCR_TIMEOUT",
        "OCR_OUTPUT_INVALID",
        "OCR_NO_TEXT",
        "OCR_PARTIAL_RESULT",
        "REFERENCE_EXPIRED",
        "RESOURCE_BLOCKED",
        "CANCELLED",
        "CLEANUP_UNVERIFIED",
        "FAILED",
    }
)


class VisualObservationError(Exception):
    """Typed failure raised by Part 8.3 screenshot capture or OCR services."""

    def __init__(self, code: str, message: str) -> None:
        self.code = code if code in OCR_ERROR_CODES else "FAILED"
        self.message = message
        super().__init__(f"[{self.code}] {message}")
