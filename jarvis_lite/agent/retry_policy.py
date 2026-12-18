"""Conservative retry policy for multi-step workflows (Phase 09 Part 9.2)."""

from __future__ import annotations

from dataclasses import dataclass

from jarvis_lite.agent.plan_schema import PlanStep
from jarvis_lite.tools.contracts import (
    ActionOutcome,
    ActionResult,
    ToolDefinition,
    ToolSideEffectType,
)

_NON_RETRYABLE_OUTCOMES: frozenset[ActionOutcome] = frozenset(
    {
        ActionOutcome.VERIFIED,
        ActionOutcome.ALREADY_IN_REQUESTED_STATE,
        ActionOutcome.DRY_RUN_COMPLETED,
        ActionOutcome.PARTIALLY_EXECUTED,
        ActionOutcome.PERMISSION_DENIED,
        ActionOutcome.FEATURE_DISABLED,
        ActionOutcome.UNSUPPORTED,
        ActionOutcome.INVALID_ARGUMENT,
        ActionOutcome.CANCELLED,
    }
)


@dataclass(frozen=True)
class RetryDecision:
    should_retry: bool
    reason: str
    error_code: str = ""


def evaluate_retry_eligibility(
    *,
    tool_def: ToolDefinition | None,
    step: PlanStep,
    result: ActionResult | None,
    step_retries_used: int,
    total_retries_used: int,
    max_retries_per_step: int = 1,
    max_total_retries: int = 2,
    cancel_requested: bool = False,
    remaining_budget_seconds: float = 0.0,
) -> RetryDecision:
    """Allow at most 1 bounded retry for safe read-only steps with no uncertain side effects."""
    if cancel_requested:
        return RetryDecision(False, "Cancellation requested.", "CANCELLED")
    if remaining_budget_seconds <= 0.5:
        return RetryDecision(False, "Insufficient remaining workflow time budget.", "WORKFLOW_TIMEOUT")
    if step_retries_used >= max_retries_per_step:
        return RetryDecision(False, "Per-step retry limit reached.", "STEP_RETRY_EXHAUSTED")
    if total_retries_used >= max_total_retries:
        return RetryDecision(False, "Workflow total retry limit reached.", "WORKFLOW_RETRY_EXHAUSTED")
    if tool_def is None:
        return RetryDecision(False, "Unknown tool definition.", "UNKNOWN_TOOL")
    if tool_def.side_effect_type != ToolSideEffectType.NONE or not step.retry_eligible:
        return RetryDecision(
            False,
            f"Tool '{step.tool_id}' has side effects ({tool_def.side_effect_type.value}) and cannot be retried.",
            "NON_IDEMPOTENT_TOOL",
        )
    if result is None:
        return RetryDecision(True, "Read-only step failed before producing a result; 1 bounded retry allowed.")
    if result.outcome in _NON_RETRYABLE_OUTCOMES:
        return RetryDecision(
            False,
            f"Outcome '{result.outcome.value}' is non-retryable.",
            result.error_code or result.outcome.value,
        )
    return RetryDecision(
        True,
        f"Read-only step outcome '{result.outcome.value}' is eligible for 1 bounded retry.",
    )
