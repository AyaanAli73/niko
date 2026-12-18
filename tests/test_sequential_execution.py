"""Tests for Part 9.2 sequential execution order and pre/post hooks."""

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


def test_sequential_execution_runs_in_strict_order_with_hooks() -> None:
    cfg = ConfigurationManager().load().config
    reg = register_builtin_tools(ToolRegistry())
    ctrl = AgentController(config=cfg)
    wf = WorkflowExecutor(config=cfg, controller=ctrl, tool_registry=reg)

    events: list[str] = []

    def _pre(step: PlanStep, _job: AgentJob) -> None:
        events.append(f"pre:{step.step_id}")

    def _dispatch(step: PlanStep, _args: dict[str, Any], job: AgentJob) -> ActionResult:
        events.append(f"exec:{step.step_id}")
        return ActionResult(
            request_id=job.request_id,
            tool_id=step.tool_id,
            status=ActionResultStatus.OK,
            outcome=ActionOutcome.VERIFIED,
            safe_message="ok",
        )

    def _post(step: PlanStep, _res: ActionResult, _job: AgentJob) -> None:
        events.append(f"post:{step.step_id}")

    res = wf.execute_instruction(
        "Open Chrome, search YouTube for Tom and Jerry, and play the first video",
        dispatch_step_fn=_dispatch,
        pre_step_hook=_pre,
        post_step_hook=_post,
        confirm_fn=lambda _p, _j: True,
    )
    assert res.status == WorkflowStatus.SUCCESS
    assert res.completed_steps == 3
    assert events == [
        "pre:s1", "exec:s1", "post:s1",
        "pre:s2", "exec:s2", "post:s2",
        "pre:s3", "exec:s3", "post:s3",
    ]
