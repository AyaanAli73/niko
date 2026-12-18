"""Stable machine-readable error codes and exceptions for Phase 04 Part 4.5 reusable workflows."""

from __future__ import annotations

from typing import Any

WORKFLOW_ERROR_CODES = frozenset(
    {
        "WORKFLOW_NOT_FOUND",
        "WORKFLOW_DISABLED",
        "WORKFLOW_DEFINITION_INVALID",
        "WORKFLOW_SCHEMA_UNSUPPORTED",
        "WORKFLOW_PARAMETER_MISSING",
        "WORKFLOW_PARAMETER_INVALID",
        "WORKFLOW_TOOL_UNAVAILABLE",
        "WORKFLOW_DEPENDENCY_INVALID",
        "WORKFLOW_DEPENDENCY_CYCLE",
        "WORKFLOW_OUTPUT_REFERENCE_INVALID",
        "WORKFLOW_PREFLIGHT_FAILED",
        "WORKFLOW_PERMISSION_DENIED",
        "WORKFLOW_CONFIRMATION_REQUIRED",
        "WORKFLOW_PLAN_STALE",
        "WORKFLOW_STEP_FAILED",
        "WORKFLOW_STEP_UNVERIFIED",
        "WORKFLOW_PARTIALLY_COMPLETED",
        "WORKFLOW_TIMEOUT",
        "WORKFLOW_CANCELLED",
        "WORKFLOW_EXECUTION_BUSY",
        "WORKFLOW_RECEIPT_NOT_FOUND",
        "WORKFLOW_RESUME_UNSAFE",
        "WORKFLOW_RESUME_EXPIRED",
        "WORKFLOW_UNDO_UNSUPPORTED",
        "WORKFLOW_UNDO_CONFLICT",
        "WORKFLOW_UNDO_CONFIRMATION_REQUIRED",
        "CANCELLED",
        "INTERNAL_ERROR",
    }
)


class WorkflowControlError(Exception):
    """Typed workflow engine exception carrying stable error codes and optional underlying causes."""

    def __init__(
        self,
        error_code: str,
        message: str,
        *,
        details: dict[str, Any] | None = None,
        remediation: str | None = None,
        side_effect_possible: bool = False,
        underlying_error_code: str | None = None,
    ) -> None:
        super().__init__(message)
        self.error_code = error_code if error_code in WORKFLOW_ERROR_CODES else "INTERNAL_ERROR"
        self.message = message
        self.details = dict(details or {})
        self.remediation = remediation
        self.side_effect_possible = side_effect_possible
        self.underlying_error_code = underlying_error_code

    def to_dict(self) -> dict[str, Any]:
        return {
            "error_code": self.error_code,
            "message": self.message,
            "details": dict(self.details),
            "remediation": self.remediation,
            "side_effect_possible": self.side_effect_possible,
            "underlying_error_code": self.underlying_error_code,
        }
