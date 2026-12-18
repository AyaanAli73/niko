"""Structured error codes and exception type for Phase 09 Part 9.1 agent controller."""

from __future__ import annotations

AGENT_ERROR_CODES = frozenset(
    {
        "AGENT_BUSY",
        "REQUEST_ALREADY_ADMITTED",
        "ILLEGAL_TRANSITION",
        "STALE_EVENT_REJECTED",
        "LATE_RESULT_REJECTED",
        "OWNERSHIP_CONFLICT",
        "OWNERSHIP_FORGED",
        "EMERGENCY_STOP_ACTIVE",
        "CLEANUP_UNVERIFIED",
        "CONFIRMATION_REQUIRED",
        "CONFIRMATION_EXPIRED",
        "CLARIFICATION_REQUIRED",
        "JOB_TIMEOUT",
        "CANCELLED",
        "SHUTTING_DOWN",
        "NO_ACTIVE_JOB",
        "PERMISSION_DENIED",
        "FAILED",
        "PLAN_INVALID_JSON",
        "PLAN_SCHEMA_ERROR",
        "FORBIDDEN_PLAN_OVERRIDE",
        "INVALID_RESULT_REFERENCE",
        "PLAN_VALIDATION_FAILED",
        "PLANNING_TIMEOUT",
        "WORKFLOW_TIMEOUT",
        "REFERENCE_DEPENDENCY_MISSING",
        "REFERENCE_FIELD_FORBIDDEN",
        "REFERENCE_SOURCE_MISSING",
        "REFERENCE_SOURCE_UNVERIFIED",
        "REFERENCE_FIELD_MISSING",
        "DEPENDENCY_FAILED",
        "TOOL_EXECUTOR_MISSING",
    }
)


class AgentError(Exception):
    """Typed failure raised by Part 9.1 AgentController and ownership services."""

    def __init__(self, code: str, message: str) -> None:
        self.code = code if code in AGENT_ERROR_CODES else "FAILED"
        self.message = message
        super().__init__(f"[{self.code}] {message}")
