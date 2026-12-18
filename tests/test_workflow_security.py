"""Tests for Part 9.2 security boundaries and confirmation enforcement."""

from __future__ import annotations

from jarvis_lite.agent.controller import AgentController
from jarvis_lite.agent.plan_schema import PlanOutputType, PlanProposal, PlanStep, WorkflowStatus
from jarvis_lite.agent.plan_validator import PlanValidator
from jarvis_lite.agent.planner import ComplexityClass, PlanningResult
from jarvis_lite.agent.workflow import WorkflowExecutor
from jarvis_lite.config import ConfigurationManager
from jarvis_lite.tools.catalog import register_builtin_tools
from jarvis_lite.tools.registry import ToolRegistry


def test_unconfirmed_high_risk_or_model_mutating_plan_blocks_execution() -> None:
    cfg = ConfigurationManager().load().config
    reg = register_builtin_tools(ToolRegistry())
    ctrl = AgentController(config=cfg)
    validator = PlanValidator(tool_registry=reg)

    class _ModelStubPlanner:
        def plan(self, _text: str, *, job_id: str) -> PlanningResult:
            prop = PlanProposal(
                output_type=PlanOutputType.PLAN,
                goal="Type text",
                steps=(PlanStep(step_id="s1", tool_id="text.type", arguments={"target": "notepad", "text": "hi"}),),
                planner_source="qwen_local",
                used_model=True,
            )
            vp = validator.validate(prop, job_id=job_id).validated_plan
            return PlanningResult(status="READY", complexity=ComplexityClass.MULTI_STEP_REASONING, proposal=prop, validated_plan=vp, used_model=True)

    wf = WorkflowExecutor(config=cfg, controller=ctrl, tool_registry=reg, planner=_ModelStubPlanner())  # type: ignore[arg-type]
    executed: list[str] = []
    res = wf.execute_instruction(
        "type hi",
        confirm_fn=lambda _p, _j: False,
        dispatch_step_fn=lambda step, _a, _j: executed.append(step.step_id),  # type: ignore[arg-type]
    )
    assert res.status == WorkflowStatus.CONFIRMATION_REQUIRED
    assert executed == []


def test_forbidden_tools_rejected_by_validator() -> None:
    reg = register_builtin_tools(ToolRegistry())
    v = PlanValidator(tool_registry=reg)
    prop = PlanProposal(
        output_type=PlanOutputType.PLAN,
        goal="nested",
        steps=(PlanStep(step_id="s1", tool_id="workflows.run", arguments={}),),
    )
    res = v.validate(prop, job_id="j_sec")
    assert res.valid is False
    assert any("forbidden" in e.lower() for e in res.errors)
