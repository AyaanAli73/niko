"""Canonical error codes and typed exceptions for JARVIS Lite voice capture."""

from __future__ import annotations

from typing import Any

VOICE_ERROR_CODES = frozenset(
    {
        "VOICE_CAPTURE_DISABLED",
        "AUDIO_BACKEND_UNAVAILABLE",
        "NO_MICROPHONE_FOUND",
        "MICROPHONE_NOT_FOUND",
        "MICROPHONE_AMBIGUOUS",
        "MICROPHONE_PERMISSION_DENIED",
        "MICROPHONE_DISCONNECTED",
        "AUDIO_STREAM_START_FAILED",
        "AUDIO_FORMAT_UNSUPPORTED",
        "CAPTURE_ALREADY_ACTIVE",
        "CAPTURE_NOT_ACTIVE",
        "CAPTURE_INVALID_STATE",
        "CAPTURE_TOO_SHORT",
        "CAPTURE_DURATION_LIMIT_EXCEEDED",
        "CAPTURE_BUFFER_OVERFLOW",
        "CAPTURE_SILENCE_ONLY",
        "CAPTURE_CLIPPED",
        "CAPTURE_EMPTY",
        "CAPTURE_CANCELLED",
        "WAV_EXPORT_DISABLED",
        "WAV_EXPORT_NOT_ALLOWED",
        "WAV_EXPORT_FAILED",
        "VOICE_NOT_IMPLEMENTED",
    }
)


class VoiceCaptureError(RuntimeError):
    """Typed failure raised inside the voice capture subsystem."""

    def __init__(
        self,
        error_code: str,
        message: str,
        *,
        remediation: str = "",
        details: dict[str, Any] | None = None,
    ) -> None:
        if error_code not in VOICE_ERROR_CODES:
            raise ValueError(f"Unrecognized voice error code '{error_code}'.")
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
