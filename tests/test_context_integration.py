"""End-to-end cross-job conversational context integration tests (Part 9.3)."""

from __future__ import annotations

from typing import Any

from niko.agent.context.manager import ContextManager
from niko.agent.controller import AgentController
from niko.agent.models import AgentJob
from niko.agent.plan_schema import PlanStep, WorkflowStatus
from niko.agent.workflow import WorkflowExecutor
from niko.config import ConfigurationManager
from niko.core.health import run_health_check
from niko.tools.catalog import register_builtin_tools
from niko.tools.contracts import ActionOutcome, ActionResult, ActionResultStatus
from niko.tools.registry import ToolRegistry


def test_cross_job_youtube_followup_and_context_reset_and_health() -> None:
    cfg = ConfigurationManager().load().config
    reg = register_builtin_tools(ToolRegistry())
    ctrl = AgentController(config=cfg)
    ctx_mgr = ContextManager(config=cfg)
    wf = WorkflowExecutor(config=cfg, controller=ctrl, tool_registry=reg, context_manager=ctx_mgr)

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

    # Job A: Search YouTube
    r_a = wf.execute_instruction(
        "Search YouTube for Python tutorials",
        dispatch_step_fn=_dispatch,
        observed_items_by_step={
            "s1": [
                {"title": "Python Tutorial #1", "result_id": "yt_1"},
                {"title": "Python Tutorial #2", "result_id": "yt_2"},
            ]
        },
    )
    assert r_a.status == WorkflowStatus.SUCCESS

    # Job B: Play first result
    r_b = wf.execute_instruction("Pehli wali chalao", dispatch_step_fn=_dispatch)
    assert r_b.status == WorkflowStatus.SUCCESS
    assert dispatched[-1] == ("browser.play_result", {"index": 1})

    # Job C: Play second original result
    r_c = wf.execute_instruction("Doosri video chalao", dispatch_step_fn=_dispatch)
    assert r_c.status == WorkflowStatus.SUCCESS
    assert dispatched[-1] == ("browser.play_result", {"index": 2})

    # Job D: Clear context
    r_d = wf.execute_instruction("Pichli search bhool jao", dispatch_step_fn=_dispatch)
    assert r_d.status == WorkflowStatus.SUCCESS
    assert ctx_mgr.store.get_active_result_sets() == ()

    # Job E: Ask for "the first one" after clearing -> safe clarification, zero execution
    before_len = len(dispatched)
    r_e = wf.execute_instruction("Play the first one", dispatch_step_fn=_dispatch)
    assert r_e.status == WorkflowStatus.CLARIFICATION_REQUIRED
    assert len(dispatched) == before_len

    # Health check reports agent_context verified
    report = run_health_check()
    ids = {c.identifier: c for c in report.components}
    assert "agent_context" in ids
    assert ids["agent_context"].verified is True
