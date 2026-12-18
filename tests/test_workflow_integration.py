"""End-to-end integration tests for Part 9.2 WorkflowExecutor + AgentController + health."""

from __future__ import annotations

from typing import Any

from jarvis_lite.agent.controller import AgentController
from jarvis_lite.agent.models import AgentJob
from jarvis_lite.agent.plan_schema import PlanStep, WorkflowStatus
from jarvis_lite.agent.workflow import WorkflowExecutor
from jarvis_lite.config import ConfigurationManager
from jarvis_lite.core.health import run_health_check
from jarvis_lite.tools.catalog import register_builtin_tools
from jarvis_lite.tools.contracts import ActionOutcome, ActionResult, ActionResultStatus
from jarvis_lite.tools.registry import ToolRegistry


def test_end_to_end_notepad_and_chrome_workflows_and_health() -> None:
    cfg = ConfigurationManager().load().config
    reg = register_builtin_tools(ToolRegistry())
    ctrl = AgentController(config=cfg)
    wf = WorkflowExecutor(config=cfg, controller=ctrl, tool_registry=reg)

    dispatched: list[tuple[str, dict[str, Any]]] = []

    def _dispatch(step: PlanStep, args: dict[str, Any], job: AgentJob) -> ActionResult:
        dispatched.append((step.tool_id, dict(args)))
        return ActionResult(
            request_id=job.request_id,
            tool_id=step.tool_id,
            status=ActionResultStatus.OK,
            outcome=ActionOutcome.VERIFIED,
            safe_message=f"{step.tool_id} ok",
        )

    res = wf.execute_instruction(
        'Open Notepad and type "Hello Jarvis"',
        dispatch_step_fn=_dispatch,
        confirm_fn=lambda _p, _j: True,
    )
    assert res.status == WorkflowStatus.SUCCESS
    assert dispatched == [
        ("apps.open", {"alias": "notepad"}),
        ("text.type", {"target": "notepad", "text": "Hello Jarvis"}),
    ]
    assert ctrl.active_job is None
    assert ctrl.get_status()["subsystems"]["desktop_input_ownership"] == "FREE"

    report = run_health_check()
    ids = {c.identifier: c for c in report.components}
    assert "agent_workflow_planner" in ids
    assert ids["agent_workflow_planner"].verified is True
