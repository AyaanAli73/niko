"""Stable error types and error codes for JARVIS Lite Phase 04 Part 4.1 scoped file search."""

from __future__ import annotations

from typing import Any

FILES_ERROR_CODES = frozenset(
    {
        "FILES_FEATURE_DISABLED",
        "ROOT_NOT_FOUND",
        "ROOT_NOT_APPROVED",
        "ROOT_APPROVAL_REQUIRED",
        "ROOT_INVALID",
        "ROOT_UNAVAILABLE",
        "PATH_VALIDATION_FAILED",
        "PATH_TRAVERSAL_BLOCKED",
        "PATH_OUTSIDE_APPROVED_ROOTS",
        "PROTECTED_PATH_BLOCKED",
        "REPARSE_POINT_SKIPPED",
        "CLOUD_PLACEHOLDER_SKIPPED",
        "FILE_NOT_FOUND",
        "FILE_REFERENCE_STALE",
        "FILE_SEARCH_FAILED",
        "SEARCH_SCAN_LIMIT_REACHED",
        "SEARCH_DEPTH_LIMIT_EXCEEDED",
        "SEARCH_TIMEOUT",
        "SEARCH_CANCELLED",
        "SEARCH_SNAPSHOT_EXPIRED",
        "INVALID_SEARCH_FILTER",
    }
)


class FileControlError(Exception):
    """Typed filesystem-control exception with stable error_code and safe details."""

    def __init__(
        self,
        error_code: str,
        message: str,
        *,
        details: dict[str, Any] | None = None,
        remediation: str | None = None,
    ) -> None:
        super().__init__(message)
        self.error_code = error_code if error_code in FILES_ERROR_CODES else "FILE_SEARCH_FAILED"
        self.message = message
        self.details = dict(details or {})
        self.remediation = remediation

    def to_dict(self) -> dict[str, Any]:
        return {
            "error_code": self.error_code,
            "message": self.message,
            "details": dict(self.details),
            "remediation": self.remediation,
        }
