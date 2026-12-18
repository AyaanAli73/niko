"""Tests for Part 9.2 step dependency validation and fail-fast skipping."""

from __future__ import annotations

from typing import Any

from jarvis_lite.agent.controller import AgentController
from jarvis_lite.agent.models import AgentJob
from jarvis_lite.agent.plan_schema import PlanOutputType, PlanProposal, PlanStep, PlanStepStatus, WorkflowStatus
from jarvis_lite.agent.plan_validator import PlanValidator
from jarvis_lite.agent.planner import ComplexityClass, PlanningResult
from jarvis_lite.agent.workflow import WorkflowExecutor
from jarvis_lite.config import ConfigurationManager
from jarvis_lite.tools.catalog import register_builtin_tools
from jarvis_lite.tools.contracts import ActionOutcome, ActionResult, ActionResultStatus
from jarvis_lite.tools.registry import ToolRegistry


def test_rejects_self_and_forward_dependencies() -> None:
    reg = register_builtin_tools(ToolRegistry())
    v = PlanValidator(tool_registry=reg)

    prop = PlanProposal(
        output_type=PlanOutputType.PLAN,
        goal="cycle",
        steps=(
            PlanStep(step_id="s1", tool_id="browser.launch", arguments={}, depends_on=("s2",)),
            PlanStep(step_id="s2", tool_id="apps.open", arguments={"alias": "notepad"}, depends_on=("s2",)),
        ),
    )
    res = v.validate(prop, job_id="j_dep")
    assert res.valid is False
    assert len(res.errors) >= 2


def test_fail_fast_skips_dependent_steps_when_earlier_step_fails() -> None:
    cfg = ConfigurationManager().load().config
    reg = register_builtin_tools(ToolRegistry())
    ctrl = AgentController(config=cfg)

    class _StubPlanner:
        def plan(self, _text: str, *, job_id: str) -> PlanningResult:
            prop = PlanProposal(
                output_type=PlanOutputType.PLAN,
                goal="3 steps",
                steps=(
                    PlanStep(step_id="s1", tool_id="browser.launch", arguments={}),
                    PlanStep(step_id="s2", tool_id="browser.search_youtube", arguments={"query": "lo-fi"}, depends_on=("s1",)),
                    PlanStep(step_id="s3", tool_id="browser.play_result", arguments={"index": 1}, depends_on=("s2",)),
                ),
            )
            vp = PlanValidator(tool_registry=reg).validate(prop, job_id=job_id).validated_plan
            return PlanningResult(status="READY", complexity=ComplexityClass.COMPOUND_DETERMINISTIC, proposal=prop, validated_plan=vp)

    wf = WorkflowExecutor(config=cfg, controller=ctrl, tool_registry=reg, planner=_StubPlanner())  # type: ignore[arg-type]

    def _dispatch(step: PlanStep, _args: dict[str, Any], job: AgentJob) -> ActionResult:
        if step.step_id == "s2":
            return ActionResult(
                request_id=job.request_id,
                tool_id=step.tool_id,
                status=ActionResultStatus.FAILED,
                outcome=ActionOutcome.FAILED,
                error_code="SEARCH_FAILED",
                safe_message="YouTube search failed.",
            )
        return ActionResult(
            request_id=job.request_id,
            tool_id=step.tool_id,
            status=ActionResultStatus.OK,
            outcome=ActionOutcome.VERIFIED,
            safe_message="ok",
        )

    res = wf.execute_instruction("test", dispatch_step_fn=_dispatch, confirm_fn=lambda _p, _j: True)
    assert res.status == WorkflowStatus.PARTIAL_SUCCESS
    assert res.completed_steps == 1
    assert res.step_results[0].status == PlanStepStatus.VERIFIED
    assert res.step_results[1].status == PlanStepStatus.FAILED
    assert res.step_results[2].status == PlanStepStatus.SKIPPED
