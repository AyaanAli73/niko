"""Canonical error codes and exceptions for Phase 06 Part 6.3 offline STT."""

from __future__ import annotations

from typing import Any

STT_ERROR_CODES = frozenset(
    {
        "STT_DISABLED",
        "STT_ASSETS_MISSING",
        "STT_MODEL_HASH_MISMATCH",
        "STT_MODEL_FORMAT_INVALID",
        "STT_RUNTIME_MISSING",
        "STT_RUNTIME_DLL_MISSING",
        "STT_RUNTIME_INCOMPATIBLE",
        "STT_AUDIO_REJECTED",
        "STT_TEMP_WAV_NOT_ALLOWED",
        "STT_LANGUAGE_UNSUPPORTED",
        "STT_RESOURCE_BLOCKED",
        "STT_PROCESS_START_FAILED",
        "STT_TIMEOUT",
        "STT_CANCELLED",
        "STT_OUTPUT_INVALID",
        "STT_OUTPUT_STALE",
        "STT_EMPTY_TRANSCRIPT",
        "STT_CLEANUP_INCOMPLETE",
        "STT_DOWNLOAD_NOT_AUTHORIZED",
        "STT_UNSAFE_PATH",
        "STT_PROCESSING_FAILED",
        "STT_PROVIDER_UNSUPPORTED",
        "STT_PROVIDER_SWITCH_DENIED",
        "STT_DEPENDENCY_MISSING",
        "STT_CONCURRENT_REQUEST_BLOCKED",
        "STT_PROVIDER_CONFLICT",
    }
)


class SttError(RuntimeError):
    """Typed exception raised inside the offline speech recognition subsystem."""

    def __init__(
        self,
        error_code: str,
        message: str,
        *,
        remediation: str = "",
        details: dict[str, Any] | None = None,
    ) -> None:
        if error_code not in STT_ERROR_CODES:
            raise ValueError(f"Unrecognized STT error code '{error_code}'.")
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
