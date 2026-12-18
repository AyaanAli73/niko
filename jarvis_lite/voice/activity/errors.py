"""Canonical error codes and exceptions for Phase 06 Part 6.2 VAD & segmentation."""

from __future__ import annotations

from typing import Any

VAD_ERROR_CODES = frozenset(
    {
        "VAD_DISABLED",
        "VAD_FORMAT_UNSUPPORTED",
        "VAD_FRAME_INVALID",
        "VAD_THRESHOLD_INVALID",
        "VAD_NO_ACTIVITY",
        "VAD_ACTIVITY_UNCERTAIN",
        "VAD_EXCESSIVE_NOISE",
        "VAD_BUFFER_LIMIT_REACHED",
        "VAD_UTTERANCE_TOO_SHORT",
        "VAD_UTTERANCE_TRUNCATED",
        "VAD_SEGMENT_INVALID",
        "VAD_LIVE_MODE_UNAVAILABLE",
        "VAD_CANCELLED",
        "VAD_PROCESSING_FAILED",
    }
)


class VadError(RuntimeError):
    """Typed exception raised by the voice activity detection and segmentation subsystem."""

    def __init__(
        self,
        error_code: str,
        message: str,
        *,
        remediation: str = "",
        details: dict[str, Any] | None = None,
    ) -> None:
        if error_code not in VAD_ERROR_CODES:
            raise ValueError(f"Unrecognized VAD error code '{error_code}'.")
        super().__init__(message)
        self.error_code = error_code
        self.message = message
        self.remediation = remediation
        self.details = dict(details or {})

    def to_dict(self) -> dict[str, Any]:
        return {
            "error_code": self.error_code,
            "message": self.message,
            "remediation": self.remediation,
            "details": self.details,
        }
