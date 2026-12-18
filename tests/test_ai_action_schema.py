"""Unit tests for Part 5.3 AIProposal contracts, allowed/forbidden keys, and JSON schema."""

from __future__ import annotations

import pytest

from jarvis_lite.brain.planning.action_schema import (
    AIProposal,
    AIProposalKind,
    build_proposal_json_schema,
)
from jarvis_lite.brain.planning.errors import (
    AI_PROPOSAL_KIND_INVALID,
    AI_SCHEMA_INVALID,
    AIPlannerError,
)
from jarvis_lite.brain.planning.proposal_parser import parse_ai_proposal


def test_parse_valid_all_four_proposal_variants() -> None:
    p1 = parse_ai_proposal(
        {"schema_version": 1, "kind": "action", "tool_id": "apps.open", "arguments": {"alias": "vscode"}}
    )
    assert p1.kind == AIProposalKind.ACTION and p1.tool_id == "apps.open"
    assert isinstance(p1, AIProposal)

    p2 = parse_ai_proposal({"schema_version": 1, "kind": "clarification", "question": "Which app?"})
    assert p2.kind == AIProposalKind.CLARIFICATION

    p3 = parse_ai_proposal({"schema_version": 1, "kind": "answer", "text": "Python is a language."})
    assert p3.kind == AIProposalKind.ANSWER

    p4 = parse_ai_proposal({"schema_version": 1, "kind": "unsupported", "reason": "Not available."})
    assert p4.kind == AIProposalKind.UNSUPPORTED


@pytest.mark.parametrize(
    ("bad_obj", "expected_code"),
    [
        ({"schema_version": 2, "kind": "answer", "text": "hi"}, AI_SCHEMA_INVALID),
        ({"schema_version": True, "kind": "answer", "text": "hi"}, AI_SCHEMA_INVALID),
        ({"schema_version": 1, "kind": "plan", "tool_id": "apps.open", "arguments": {}}, AI_PROPOSAL_KIND_INVALID),
        ({"schema_version": 1, "kind": "action", "tool_id": "apps.open"}, AI_SCHEMA_INVALID),
        ({"schema_version": 1, "kind": "clarification", "question": "Which?", "tool_id": "apps.open"}, AI_SCHEMA_INVALID),
        ({"schema_version": 1, "kind": "action", "tool_id": "apps.open", "arguments": {"permission_granted": True}}, AI_SCHEMA_INVALID),
        ({"schema_version": 1, "kind": "answer", "text": "hi", "security_override": True}, AI_SCHEMA_INVALID),
    ],
)
def test_parse_ai_proposal_rejects_invalid_and_forged_schemas(bad_obj: dict, expected_code: str) -> None:
    with pytest.raises(AIPlannerError) as exc:
        parse_ai_proposal(bad_obj)
    assert exc.value.error_code == expected_code


def test_build_proposal_json_schema_constrains_candidates() -> None:
    schema = build_proposal_json_schema(("apps.open", "audio.set_volume"))
    assert schema["additionalProperties"] is False
    assert schema["properties"]["tool_id"]["enum"] == ["apps.open", "audio.set_volume"]
    assert schema["properties"]["schema_version"]["enum"] == [1]
