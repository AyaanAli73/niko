"""Tests for Part 9.2 monotonic time budgets and timeout enforcement."""

from __future__ import annotations

from typing import Any

import pytest

from jarvis_lite.agent.budgets import WorkflowBudgetTracker
from jarvis_lite.agent.controller import AgentController
from jarvis_lite.agent.errors import AgentError
from jarvis_lite.agent.models import AgentJob
from jarvis_lite.agent.plan_schema import PlanStep, WorkflowStatus
from jarvis_lite.agent.workflow import WorkflowExecutor
from jarvis_lite.config import ConfigurationManager
from jarvis_lite.tools.catalog import register_builtin_tools
from jarvis_lite.tools.contracts import ActionOutcome, ActionResult, ActionResultStatus
from jarvis_lite.tools.registry import ToolRegistry


def test_budget_tracker_enforces_60s_execution_and_180s_job_caps() -> None:
    now = [100.0]
    tracker = WorkflowBudgetTracker(
        execution_timeout_seconds=60.0,
        job_lifetime_seconds=180.0,
        clock=lambda: now[0],
    )
    tracker.start_execution()
    now[0] = 161.0
    with pytest.raises(AgentError) as exc:
        tracker.check_execution_budget()
    assert exc.value.code == "WORKFLOW_TIMEOUT"

    now[0] = 281.0
    with pytest.raises(AgentError) as exc2:
        tracker.check_execution_budget()
    assert exc2.value.code == "JOB_TIMEOUT"


def test_workflow_stops_cleanly_when_execution_budget_exhausted() -> None:
    now = [10.0]
    cfg = ConfigurationManager().load().config
    reg = register_builtin_tools(ToolRegistry())
    ctrl = AgentController(config=cfg)
    wf = WorkflowExecutor(config=cfg, controller=ctrl, tool_registry=reg, clock=lambda: now[0])

    def _dispatch(step: PlanStep, _args: dict[str, Any], job: AgentJob) -> ActionResult:
        # Advance synthetic clock past 60s after step 1
        now[0] += 65.0
        return ActionResult(
            request_id=job.request_id,
            tool_id=step.tool_id,
            status=ActionResultStatus.OK,
            outcome=ActionOutcome.VERIFIED,
            safe_message="ok",
        )

    res = wf.execute_instruction(
        "Open Chrome, search YouTube for lo-fi, and play the first video",
        dispatch_step_fn=_dispatch,
        confirm_fn=lambda _p, _j: True,
    )
    assert res.status == WorkflowStatus.TIMED_OUT
    assert res.timed_out is True
    assert res.completed_steps == 1
