"""Stable machine-readable error codes for Phase 04 Part 4.3 text editing and GUI Unicode typing."""

from __future__ import annotations

from typing import Any

TEXT_CONTROL_ERROR_CODES = frozenset(
    {
        "TEXT_READ_PERMISSION_DENIED",
        "TEXT_WRITE_PERMISSION_DENIED",
        "TEXT_REPLACEMENT_PERMISSION_DENIED",
        "TEXT_FEATURE_DISABLED",
        "TEXT_FILE_UNSUPPORTED",
        "TEXT_ENCODING_UNSUPPORTED",
        "TEXT_FILE_TOO_LARGE",
        "TEXT_PAYLOAD_TOO_LARGE",
        "TEXT_CONTENT_CONFLICT",
        "TEXT_CONTENT_VERSION_STALE",
        "TEXT_MATCH_NOT_FOUND",
        "TEXT_MATCH_AMBIGUOUS",
        "FILE_NOT_EMPTY",
        "NO_CONTENT_CHANGE",
        "BACKUP_CREATION_FAILED",
        "BACKUP_VERIFICATION_FAILED",
        "BACKUP_STORAGE_LIMIT_REACHED",
        "TEMP_FILE_CREATION_FAILED",
        "STAGED_CONTENT_VERIFICATION_FAILED",
        "ATOMIC_REPLACEMENT_FAILED",
        "TEXT_METADATA_UNSUPPORTED",
        "TEXT_WRITE_UNVERIFIED",
        "TEXT_TARGET_NOT_FOUND",
        "TEXT_TARGET_UNSUPPORTED",
        "TEXT_TARGET_FOCUS_LOST",
        "EDITABLE_CONTROL_UNVERIFIED",
        "TEXT_SELECTION_UNCERTAIN",
        "UNICODE_INPUT_UNSUPPORTED",
        "CLIPBOARD_BUSY",
        "CLIPBOARD_PRESERVATION_UNSUPPORTED",
        "CLIPBOARD_CHANGED_EXTERNALLY",
        "TEXT_INPUT_PARTIAL",
        "CONFIRMATION_REQUIRED",
        "CONFIRMATION_INVALID",
        "CONFIRMATION_EXPIRED",
        "PERMISSION_DENIED",
        "TARGET_CHANGED",
        "CANCELLED",
        "DESTINATION_ALREADY_EXISTS",
        "SOURCE_NOT_FOUND",
        "PATH_OUTSIDE_APPROVED_ROOT",
        "PROTECTED_PATH",
        "REPARSE_POINT_REJECTED",
        "FILE_SHARING_VIOLATION",
        "TEXT_TIMEOUT",
        "INTERNAL_ERROR",
    }
)


class TextControlError(Exception):
    """Typed text-editing / Unicode-typing error with stable error_code."""

    def __init__(
        self,
        error_code: str,
        message: str,
        *,
        details: dict[str, Any] | None = None,
        remediation: str | None = None,
        side_effect_possible: bool = False,
    ) -> None:
        super().__init__(message)
        self.error_code = error_code if error_code in TEXT_CONTROL_ERROR_CODES else "INTERNAL_ERROR"
        self.message = message
        self.details = dict(details or {})
        self.remediation = remediation
        self.side_effect_possible = side_effect_possible

    def to_dict(self) -> dict[str, Any]:
        return {
            "error_code": self.error_code,
            "message": self.message,
            "details": dict(self.details),
            "remediation": self.remediation,
            "side_effect_possible": self.side_effect_possible,
        }
