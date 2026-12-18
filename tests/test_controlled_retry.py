"""Tests for Part 9.2 controlled retry policy."""

from __future__ import annotations

from jarvis_lite.agent.plan_schema import PlanStep
from jarvis_lite.agent.retry_policy import evaluate_retry_eligibility
from jarvis_lite.tools.catalog import register_builtin_tools
from jarvis_lite.tools.contracts import ActionOutcome, ActionResult, ActionResultStatus
from jarvis_lite.tools.registry import ToolRegistry


def test_read_only_allows_one_retry_and_side_effect_never_retries() -> None:
    reg = register_builtin_tools(ToolRegistry())
    ro_def = reg.get("windows.active")
    ro_step = PlanStep(step_id="s1", tool_id="windows.active", retry_eligible=True)
    timeout_res = ActionResult(
        request_id="r1",
        tool_id="windows.active",
        status=ActionResultStatus.FAILED,
        outcome=ActionOutcome.TIMEOUT,
        safe_message="Timed out.",
    )
    d1 = evaluate_retry_eligibility(
        tool_def=ro_def,
        step=ro_step,
        result=timeout_res,
        step_retries_used=0,
        total_retries_used=0,
        remaining_budget_seconds=10.0,
    )
    assert d1.should_retry is True

    d2 = evaluate_retry_eligibility(
        tool_def=ro_def,
        step=ro_step,
        result=timeout_res,
        step_retries_used=1,
        total_retries_used=1,
        remaining_budget_seconds=10.0,
    )
    assert d2.should_retry is False

    # Mutating tool (text.type) must never retry
    mut_def = reg.get("text.type")
    mut_step = PlanStep(step_id="s2", tool_id="text.type", retry_eligible=False)
    d3 = evaluate_retry_eligibility(
        tool_def=mut_def,
        step=mut_step,
        result=timeout_res,
        step_retries_used=0,
        total_retries_used=0,
        remaining_budget_seconds=10.0,
    )
    assert d3.should_retry is False
