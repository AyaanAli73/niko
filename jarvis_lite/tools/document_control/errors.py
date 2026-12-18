"""Stable machine-readable error codes and exceptions for Phase 04 Part 4.4 document operations."""

from __future__ import annotations

from typing import Any

DOCUMENT_CONTROL_ERROR_CODES = frozenset(
    {
        "DOCUMENT_FEATURE_DISABLED",
        "DOCUMENT_NOT_FOUND",
        "DOCUMENT_REFERENCE_STALE",
        "DOCUMENT_TYPE_UNSUPPORTED",
        "DOCUMENT_ACCESS_DENIED",
        "DOCUMENT_OPEN_PERMISSION_DENIED",
        "DOCUMENT_CONTENT_PERMISSION_DENIED",
        "DOCUMENT_ASSOCIATION_UNVERIFIED",
        "VIEWER_NOT_AVAILABLE",
        "DOCUMENT_OPEN_UNVERIFIED",
        "DOCUMENT_OPEN_FAILED",
        "DOCUMENT_CHANGED_SINCE_READ",
        "DOCUMENT_CONTEXT_NOT_FOUND",
        "DOCUMENT_AMBIGUOUS",
        "PDF_DEPENDENCY_UNAVAILABLE",
        "PDF_EXTRACTION_DISABLED",
        "INVALID_PDF_HEADER",
        "PDF_PARSE_FAILED",
        "PDF_ENCRYPTED",
        "PDF_TOO_LARGE",
        "PDF_PAGE_LIMIT_REACHED",
        "PAGE_OUT_OF_RANGE",
        "INVALID_PAGE_RANGE",
        "NO_EXTRACTABLE_TEXT",
        "PDF_TEXT_TRUNCATED",
        "PDF_PROCESSING_TIMEOUT",
        "PDF_MEMORY_LIMIT_REACHED",
        "PDF_WORKER_START_FAILED",
        "PDF_WORKER_PROTOCOL_ERROR",
        "PDF_WORKER_RESOURCE_CONTROL_FAILED",
        "PDF_WORKER_CLEANUP_UNVERIFIED",
        "PDF_SEARCH_INCOMPLETE",
        "SEARCH_QUERY_MISSING",
        "SEARCH_QUERY_TOO_LONG",
        "CANCELLED",
        "PROTECTED_PATH",
        "REPARSE_POINT_REJECTED",
        "PATH_OUTSIDE_APPROVED_ROOT",
        "INTERNAL_ERROR",
    }
)


class DocumentControlError(Exception):
    """Typed document operations error carrying stable code and safe remediation."""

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
        self.error_code = error_code if error_code in DOCUMENT_CONTROL_ERROR_CODES else "INTERNAL_ERROR"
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
