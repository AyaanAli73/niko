"""Canonical error codes and exception type for Phase 07 Part 7.1 offline TTS."""

from __future__ import annotations

from typing import Any

TTS_ERROR_CODES = frozenset(
    {
        "TTS_DISABLED",
        "TTS_DEPENDENCY_MISSING",
        "TTS_ASSETS_MISSING",
        "TTS_MODEL_HASH_MISMATCH",
        "TTS_UNSAFE_PATH",
        "TTS_DOWNLOAD_NOT_AUTHORIZED",
        "TTS_LANGUAGE_UNSUPPORTED",
        "TTS_VOICE_MISMATCH",
        "TTS_PHONEMIZER_UNAVAILABLE",
        "TTS_UNKNOWN_PHONEME",
        "TTS_INPUT_TOO_LONG",
        "TTS_CONTEXT_LIMIT_EXCEEDED",
        "TTS_WAVEFORM_INVALID",
        "TTS_DURATION_EXCEEDED",
        "TTS_PLAYBACK_FAILED",
        "TTS_SAPI_UNAVAILABLE",
        "TTS_HINDI_SAPI_UNAVAILABLE",
        "TTS_RESOURCE_BLOCKED",
        "TTS_CANCELLED",
        "TTS_CLEANUP_UNVERIFIED",
        "TTS_SYNTHESIS_FAILED",
    }
)


class TtsError(RuntimeError):
    """Typed exception raised inside JARVIS Lite speech synthesis and playback."""

    def __init__(
        self,
        error_code: str,
        message: str,
        *,
        remediation: str = "",
        details: dict[str, Any] | None = None,
    ) -> None:
        if error_code not in TTS_ERROR_CODES:
            raise ValueError(f"Unrecognized TTS error code '{error_code}'.")
        super().__init__(message)
        self.error_code = error_code
        self.message = message
        self.remediation = remediation
        self.details = dict(details or {})

    @property
    def code(self) -> str:
        return self.error_code

    def to_dict(self) -> dict[str, Any]:
        return {
            "error_code": self.error_code,
            "message": self.message,
            "remediation": self.remediation,
            "details": self.details,
        }
