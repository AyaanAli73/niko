"""Tests for Part 9.2 EphemeralWorkflowResultStore and $ref safety."""

from __future__ import annotations

import pytest

from jarvis_lite.agent.errors import AgentError
from jarvis_lite.agent.plan_schema import PlanOutputType, PlanProposal, PlanStep
from jarvis_lite.agent.plan_validator import PlanValidator
from jarvis_lite.agent.references import EphemeralWorkflowResultStore
from jarvis_lite.tools.catalog import register_builtin_tools
from jarvis_lite.tools.registry import ToolRegistry


def test_verified_ref_resolves_and_unverified_or_unsafe_blocked() -> None:
    store = EphemeralWorkflowResultStore(job_id="j1", plan_id="p1")
    store.record_step_output("s1", verified=True, fields={"title": "Tom and Jerry", "password": "secret"})

    step2 = PlanStep(
        step_id="s2",
        tool_id="browser.search_google",
        arguments={"query": "$ref:s1.title"},
        depends_on=("s1",),
    )
    resolved = store.resolve_arguments(step2)
    assert resolved == {"query": "Tom and Jerry"}

    # Unverified source rejected
    store.record_step_output("s3", verified=False, fields={"title": "Bad"})
    step4 = PlanStep(
        step_id="s4",
        tool_id="browser.search_google",
        arguments={"query": "$ref:s3.title"},
        depends_on=("s3",),
    )
    with pytest.raises(AgentError) as exc:
        store.resolve_arguments(step4)
    assert exc.value.code == "REFERENCE_SOURCE_UNVERIFIED"

    # Missing dependency edge rejected
    step_no_dep = PlanStep(
        step_id="s5",
        tool_id="browser.search_google",
        arguments={"query": "$ref:s1.title"},
        depends_on=(),
    )
    with pytest.raises(AgentError) as exc2:
        store.resolve_arguments(step_no_dep)
    assert exc2.value.code == "REFERENCE_DEPENDENCY_MISSING"


def test_validator_rejects_ref_without_dependency_or_disallowed_field() -> None:
    reg = register_builtin_tools(ToolRegistry())
    v = PlanValidator(tool_registry=reg)
    prop = PlanProposal(
        output_type=PlanOutputType.PLAN,
        goal="ref check",
        steps=(
            PlanStep(step_id="s1", tool_id="browser.current_url", arguments={}),
            PlanStep(
                step_id="s2",
                tool_id="browser.search_google",
                arguments={"query": "$ref:s1.url"},
                depends_on=(),
            ),
        ),
    )
    res = v.validate(prop, job_id="j_ref")
    assert res.valid is False
    assert any("depends_on" in e for e in res.errors)
