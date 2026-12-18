"""Stable machine-readable error catalog for Phase 04 Part 4.2 filesystem mutations."""

from __future__ import annotations

from typing import Any

FILE_MUTATION_ERROR_CODES = frozenset(
    {
        "FILE_WRITE_DISABLED",
        "FILE_WRITE_PERMISSION_DENIED",
        "INVALID_FILENAME",
        "RESERVED_FILENAME",
        "UNSUPPORTED_FILE_EXTENSION",
        "PARENT_DIRECTORY_NOT_FOUND",
        "PARENT_IDENTITY_CHANGED",
        "DESTINATION_ALREADY_EXISTS",
        "DESTINATION_COLLISION",
        "SOURCE_NOT_FOUND",
        "SOURCE_IDENTITY_CHANGED",
        "SOURCE_TYPE_MISMATCH",
        "FILE_REFERENCE_STALE",
        "ROOT_MUTATION_FORBIDDEN",
        "CROSS_DIRECTORY_MOVE_UNSUPPORTED",
        "EXTENSION_CHANGE_NOT_ALLOWED",
        "CASE_ONLY_RENAME_UNSUPPORTED",
        "NONEMPTY_FOLDER_UNSUPPORTED",
        "REPARSE_POINT_REJECTED",
        "PROTECTED_PATH",
        "PATH_OUTSIDE_APPROVED_ROOT",
        "FILE_SHARING_VIOLATION",
        "FILESYSTEM_READ_ONLY",
        "STORAGE_INSUFFICIENT",
        "MUTATION_UNVERIFIED",
        "MUTATION_AMBIGUOUS",
        "MUTATION_TIMEOUT",
        "CONFIRMATION_REQUIRED",
        "CONFIRMATION_INVALID",
        "CONFIRMATION_EXPIRED",
        "CANCELLED",
        "INTERNAL_ERROR",
    }
)


class FileMutationError(Exception):
    """Typed filesystem mutation error carrying stable error_code and sanitized metadata."""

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
        self.error_code = error_code if error_code in FILE_MUTATION_ERROR_CODES else "INTERNAL_ERROR"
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
