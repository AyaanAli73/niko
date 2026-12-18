"""Tests for Part 9.2 independent PlanValidator."""

from __future__ import annotations

from jarvis_lite.agent.plan_schema import PlanOutputType, PlanProposal, PlanStep
from jarvis_lite.agent.plan_validator import PlanValidator
from jarvis_lite.tools.catalog import register_builtin_tools
from jarvis_lite.tools.registry import ToolRegistry


def _validator() -> PlanValidator:
    reg = register_builtin_tools(ToolRegistry())
    return PlanValidator(tool_registry=reg, max_steps=8)


def test_valid_compound_plan_passes() -> None:
    v = _validator()
    prop = PlanProposal(
        output_type=PlanOutputType.PLAN,
        goal="Search YouTube",
        steps=(
            PlanStep(step_id="s1", tool_id="browser.launch", arguments={}),
            PlanStep(
                step_id="s2",
                tool_id="browser.search_youtube",
                arguments={"query": "Tom and Jerry"},
                depends_on=("s1",),
            ),
        ),
    )
    res = v.validate(prop, job_id="job_1")
    assert res.valid is True
    assert res.validated_plan is not None
    assert len(res.validated_plan.plan_digest) == 64


def test_rejects_unknown_tool_and_unknown_argument() -> None:
    v = _validator()
    prop = PlanProposal(
        output_type=PlanOutputType.PLAN,
        goal="Bad",
        steps=(
            PlanStep(step_id="s1", tool_id="nonexistent.tool", arguments={}),
            PlanStep(step_id="s2", tool_id="apps.open", arguments={"alias": "notepad", "extra_hack": 1}),
        ),
    )
    res = v.validate(prop, job_id="job_1")
    assert res.valid is False
    assert any("unknown tool" in e.lower() for e in res.errors)
    assert any("unknown argument" in e.lower() for e in res.errors)


def test_rejects_more_than_8_steps_and_missing_required_arg() -> None:
    v = _validator()
    steps = tuple(
        PlanStep(step_id=f"s{i + 1}", tool_id="browser.launch", arguments={})
        for i in range(9)
    )
    res9 = v.validate(PlanProposal(output_type=PlanOutputType.PLAN, goal="too long", steps=steps), job_id="j")
    assert res9.valid is False
    assert res9.error_code == "MAX_STEPS_EXCEEDED"

    missing_req = PlanProposal(
        output_type=PlanOutputType.PLAN,
        goal="missing arg",
        steps=(PlanStep(step_id="s1", tool_id="apps.open", arguments={}),),
    )
    res_req = v.validate(missing_req, job_id="j")
    assert res_req.valid is False
    assert any("missing required argument" in e.lower() for e in res_req.errors)
