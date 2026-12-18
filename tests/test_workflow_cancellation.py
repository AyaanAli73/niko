"""Tests for Part 9.2 workflow cancellation and emergency stop."""

from __future__ import annotations

from typing import Any

from jarvis_lite.agent.controller import AgentController
from jarvis_lite.agent.models import AgentJob
from jarvis_lite.agent.plan_schema import PlanStep, WorkflowStatus
from jarvis_lite.agent.workflow import WorkflowExecutor
from jarvis_lite.config import ConfigurationManager
from jarvis_lite.tools.catalog import register_builtin_tools
from jarvis_lite.tools.contracts import ActionOutcome, ActionResult, ActionResultStatus
from jarvis_lite.tools.registry import ToolRegistry


def test_cancel_between_steps_stops_remaining_steps() -> None:
    cfg = ConfigurationManager().load().config
    reg = register_builtin_tools(ToolRegistry())
    ctrl = AgentController(config=cfg)
    wf = WorkflowExecutor(config=cfg, controller=ctrl, tool_registry=reg)

    def _dispatch(step: PlanStep, _args: dict[str, Any], job: AgentJob) -> ActionResult:
        if step.step_id == "s1":
            ctrl.cancel_current_job(reason="User pressed stop")
        return ActionResult(
            request_id=job.request_id,
            tool_id=step.tool_id,
            status=ActionResultStatus.OK,
            outcome=ActionOutcome.VERIFIED,
            safe_message="ok",
        )

    res = wf.execute_instruction(
        "Open Chrome, search YouTube for Tom and Jerry, and play the first video",
        dispatch_step_fn=_dispatch,
        confirm_fn=lambda _p, _j: True,
    )
    assert res.status == WorkflowStatus.CANCELLED
    assert res.cancelled is True
    assert res.completed_steps == 1
