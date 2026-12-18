"""Tests for Part 9.2 PlanProposal schema and strict JSON parsing."""

from __future__ import annotations

import pytest

from jarvis_lite.agent.errors import AgentError
from jarvis_lite.agent.plan_schema import (
    PlanOutputType,
    ResultReference,
    build_plan_proposal_from_dict,
    parse_plan_json,
)


def test_parse_valid_plan_json() -> None:
    raw = (
        '{"output_type": "plan", "goal": "Open Notepad and type hello", '
        '"steps": [{"step_id": "s1", "tool_id": "apps.open", "arguments": {"alias": "notepad"}, '
        '"depends_on": [], "expected_outcome": "Notepad open"}]}'
    )
    parsed = parse_plan_json(raw)
    proposal = build_plan_proposal_from_dict(parsed)
    assert proposal.output_type == PlanOutputType.PLAN
    assert len(proposal.steps) == 1
    assert proposal.steps[0].tool_id == "apps.open"


def test_parse_rejects_prose_and_duplicate_keys() -> None:
    with pytest.raises(AgentError) as exc1:
        parse_plan_json('Sure! {"output_type": "plan", "steps": []}')
    assert exc1.value.code == "PLAN_INVALID_JSON"

    with pytest.raises(AgentError) as exc2:
        parse_plan_json('{"output_type": "plan", "output_type": "unsupported"}')
    assert exc2.value.code == "PLAN_INVALID_JSON"


def test_parse_rejects_nan_and_excessive_depth() -> None:
    with pytest.raises(AgentError):
        parse_plan_json('{"output_type": "plan", "x": NaN}')

    deep = '{"a":' * 10 + '1' + '}' * 10
    with pytest.raises(AgentError):
        parse_plan_json(deep, max_depth=8)


def test_rejects_forbidden_override_keys_and_bad_ref() -> None:
    with pytest.raises(AgentError) as exc:
        build_plan_proposal_from_dict(
            {
                "output_type": "plan",
                "goal": "x",
                "approved": True,
                "steps": [{"step_id": "s1", "tool_id": "apps.open", "arguments": {"alias": "notepad"}}],
            }
        )
    assert exc.value.code == "FORBIDDEN_PLAN_OVERRIDE"

    with pytest.raises(AgentError):
        ResultReference.parse("$ref:s1.__class__")
