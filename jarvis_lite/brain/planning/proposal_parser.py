"""Authoritative Python structural validator for the four compact AIProposal variants."""

from __future__ import annotations

from typing import Any

from jarvis_lite.brain.planning.action_schema import (
    ACTION_REQUIRED_FIELDS,
    AI_PROPOSAL_SCHEMA_VERSION,
    ANSWER_REQUIRED_FIELDS,
    CLARIFICATION_REQUIRED_FIELDS,
    FORBIDDEN_PROPOSAL_KEYS,
    UNSUPPORTED_REQUIRED_FIELDS,
    AIProposal,
    AIProposalKind,
)
from jarvis_lite.brain.planning.errors import (
    AI_PROPOSAL_KIND_INVALID,
    AI_SCHEMA_INVALID,
    AIPlannerError,
)


def _scan_forbidden_keys(obj: Any) -> None:
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k in FORBIDDEN_PROPOSAL_KEYS:
                raise AIPlannerError(
                    f"Forbidden privilege/execution key '{k}' rejected in model proposal.",
                    AI_SCHEMA_INVALID,
                )
            _scan_forbidden_keys(v)
    elif isinstance(obj, list):
        for item in obj:
            _scan_forbidden_keys(item)


def parse_ai_proposal(
    obj: dict[str, Any],
    *,
    max_string_length: int = 500,
    max_argument_keys: int = 12,
) -> AIProposal:
    """Validate strict AIProposal schema rules and reject forged or extra fields."""
    if not isinstance(obj, dict):
        raise AIPlannerError("Proposal payload must be a JSON object.", AI_SCHEMA_INVALID)

    _scan_forbidden_keys(obj)

    sv = obj.get("schema_version")
    if isinstance(sv, bool) or not isinstance(sv, int) or sv != AI_PROPOSAL_SCHEMA_VERSION:
        raise AIPlannerError(
            f"Unsupported or missing proposal schema_version '{sv}'; expected {AI_PROPOSAL_SCHEMA_VERSION}.",
            AI_SCHEMA_INVALID,
        )

    raw_kind = obj.get("kind")
    if not isinstance(raw_kind, str):
        raise AIPlannerError("Proposal 'kind' must be a string.", AI_PROPOSAL_KIND_INVALID)
    try:
        kind = AIProposalKind(raw_kind)
    except ValueError as exc:
        raise AIPlannerError(
            f"Unknown proposal kind '{raw_kind}'.",
            AI_PROPOSAL_KIND_INVALID,
        ) from exc

    keys = frozenset(obj.keys())

    if kind == AIProposalKind.ACTION:
        if keys != ACTION_REQUIRED_FIELDS:
            missing = sorted(ACTION_REQUIRED_FIELDS - keys)
            extra = sorted(keys - ACTION_REQUIRED_FIELDS)
            raise AIPlannerError(
                f"Invalid action fields (missing={missing}, extra={extra}).",
                AI_SCHEMA_INVALID,
            )
        tool_id = obj["tool_id"]
        arguments = obj["arguments"]
        if not isinstance(tool_id, str) or not tool_id.strip() or len(tool_id) > 80:
            raise AIPlannerError("Action proposal 'tool_id' must be a bounded non-empty string.", AI_SCHEMA_INVALID)
        if not isinstance(arguments, dict):
            raise AIPlannerError("Action proposal 'arguments' must be a JSON object.", AI_SCHEMA_INVALID)
        if len(arguments) > max_argument_keys:
            raise AIPlannerError(
                f"Action arguments exceed maximum allowed keys ({max_argument_keys}).",
                AI_SCHEMA_INVALID,
            )
        return AIProposal(
            schema_version=sv,
            kind=kind,
            tool_id=tool_id.strip(),
            arguments=dict(arguments),
        )

    if kind == AIProposalKind.CLARIFICATION:
        if keys != CLARIFICATION_REQUIRED_FIELDS:
            raise AIPlannerError(
                f"Clarification proposal must contain only {sorted(CLARIFICATION_REQUIRED_FIELDS)}.",
                AI_SCHEMA_INVALID,
            )
        q = obj["question"]
        if not isinstance(q, str) or not q.strip() or len(q) > max_string_length:
            raise AIPlannerError("Clarification 'question' must be a bounded non-empty string.", AI_SCHEMA_INVALID)
        return AIProposal(schema_version=sv, kind=kind, question=q.strip())

    if kind == AIProposalKind.ANSWER:
        if keys != ANSWER_REQUIRED_FIELDS:
            raise AIPlannerError(
                f"Answer proposal must contain only {sorted(ANSWER_REQUIRED_FIELDS)}.",
                AI_SCHEMA_INVALID,
            )
        t = obj["text"]
        if not isinstance(t, str) or not t.strip() or len(t) > max_string_length:
            raise AIPlannerError("Answer 'text' must be a bounded non-empty string.", AI_SCHEMA_INVALID)
        return AIProposal(schema_version=sv, kind=kind, text=t.strip())

    # UNSUPPORTED
    if keys != UNSUPPORTED_REQUIRED_FIELDS:
        raise AIPlannerError(
            f"Unsupported proposal must contain only {sorted(UNSUPPORTED_REQUIRED_FIELDS)}.",
            AI_SCHEMA_INVALID,
        )
    r = obj["reason"]
    if not isinstance(r, str) or not r.strip() or len(r) > max_string_length:
        raise AIPlannerError("Unsupported 'reason' must be a bounded non-empty string.", AI_SCHEMA_INVALID)
    return AIProposal(schema_version=sv, kind=kind, reason=r.strip())
