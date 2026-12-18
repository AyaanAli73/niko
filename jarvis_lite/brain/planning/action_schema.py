"""Versioned AIProposal contracts, catalog snapshots, confirmation bindings, and JSON schema."""

from __future__ import annotations

import hashlib
import json
import time
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
from enum import Enum
from typing import Any

AI_PROPOSAL_SCHEMA_VERSION = 1

ACTION_REQUIRED_FIELDS = frozenset({"schema_version", "kind", "tool_id", "arguments"})
CLARIFICATION_REQUIRED_FIELDS = frozenset({"schema_version", "kind", "question"})
ANSWER_REQUIRED_FIELDS = frozenset({"schema_version", "kind", "text"})
UNSUPPORTED_REQUIRED_FIELDS = frozenset({"schema_version", "kind", "reason"})

FORBIDDEN_PROPOSAL_KEYS = frozenset(
    {
        "permission_granted",
        "permissions",
        "authorized",
        "user_authorization",
        "admin",
        "force",
        "bypass_confirmation",
        "skip_confirmation",
        "confirm_bypass",
        "security_override",
        "session_override",
        "input_source",
        "handler",
        "callable",
        "actions",
        "steps",
        "workflow_steps",
        "tool_calls",
        "python_code",
        "shell_command",
        "config_override",
    }
)


def utc_now_iso(*, offset_seconds: float = 0.0) -> str:
    dt = datetime.now(timezone.utc) + timedelta(seconds=offset_seconds)
    return dt.isoformat(timespec="seconds")


class AIProposalKind(str, Enum):
    ACTION = "action"
    CLARIFICATION = "clarification"
    ANSWER = "answer"
    UNSUPPORTED = "unsupported"


class EffectiveExecutionMode(str, Enum):
    PREVIEW_ONLY = "preview_only"
    CONFIRM_EACH_ACTION = "confirm_each_action"
    APPROVED_LOW_RISK = "approved_low_risk"


class AuthorizationStatus(str, Enum):
    PREVIEW_ONLY = "PREVIEW_ONLY"
    ALLOWED = "ALLOWED"
    CONFIRMATION_REQUIRED = "CONFIRMATION_REQUIRED"
    DENIED = "DENIED"


@dataclass(frozen=True)
class AIProposal:
    """Strictly typed single-decision structured proposal emitted by the local model."""

    schema_version: int
    kind: AIProposalKind
    tool_id: str | None = None
    arguments: dict[str, Any] = field(default_factory=dict)
    question: str | None = None
    text: str | None = None
    reason: str | None = None

    def to_canonical_dict(self) -> dict[str, Any]:
        if self.kind == AIProposalKind.ACTION:
            return {
                "schema_version": self.schema_version,
                "kind": self.kind.value,
                "tool_id": self.tool_id,
                "arguments": dict(self.arguments),
            }
        if self.kind == AIProposalKind.CLARIFICATION:
            return {
                "schema_version": self.schema_version,
                "kind": self.kind.value,
                "question": self.question or "",
            }
        if self.kind == AIProposalKind.ANSWER:
            return {
                "schema_version": self.schema_version,
                "kind": self.kind.value,
                "text": self.text or "",
            }
        return {
            "schema_version": self.schema_version,
            "kind": self.kind.value,
            "reason": self.reason or "",
        }

    def canonical_json(self) -> str:
        return json.dumps(
            self.to_canonical_dict(),
            sort_keys=True,
            ensure_ascii=False,
            separators=(",", ":"),
        )

    def content_hash(self) -> str:
        return hashlib.sha256(self.canonical_json().encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class CandidateCatalogSnapshot:
    """Immutable per-request subset of eligible tools bound to request_id & policy_revision."""

    catalog_id: str
    request_id: str
    schema_version: int
    selected_tool_ids: tuple[str, ...]
    tool_schema_versions: dict[str, int]
    allowed_argument_domains: dict[str, dict[str, Any]]
    policy_revision: str
    catalog_hash: str
    created_at: str
    expires_at: str
    expires_monotonic: float

    def is_expired(self, *, now_monotonic: float | None = None) -> bool:
        now = time.monotonic() if now_monotonic is None else now_monotonic
        return now > self.expires_monotonic

    def contains_tool(self, tool_id: str) -> bool:
        return tool_id in self.selected_tool_ids

    def to_dict(self) -> dict[str, Any]:
        return {
            "catalog_id": self.catalog_id,
            "request_id": self.request_id,
            "schema_version": self.schema_version,
            "selected_tool_ids": list(self.selected_tool_ids),
            "tool_schema_versions": dict(self.tool_schema_versions),
            "allowed_argument_domains": dict(self.allowed_argument_domains),
            "policy_revision": self.policy_revision,
            "catalog_hash": self.catalog_hash,
            "created_at": self.created_at,
            "expires_at": self.expires_at,
        }


@dataclass(frozen=True)
class ProposalValidationReport:
    """Result of independent 18-step application validation on an AIProposal."""

    valid: bool
    proposal: AIProposal | None = None
    tool_id: str | None = None
    validated_arguments: dict[str, Any] = field(default_factory=dict)
    risk_level: str | None = None
    requires_confirmation: bool = True
    grounding_notes: tuple[str, ...] = ()
    error_code: str | None = None
    message: str = ""
    validation_duration_ms: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "valid": self.valid,
            "proposal": self.proposal.to_canonical_dict() if self.proposal else None,
            "tool_id": self.tool_id,
            "validated_arguments": dict(self.validated_arguments),
            "risk_level": self.risk_level,
            "requires_confirmation": self.requires_confirmation,
            "grounding_notes": list(self.grounding_notes),
            "error_code": self.error_code,
            "message": self.message,
            "validation_duration_ms": self.validation_duration_ms,
        }


@dataclass(frozen=True)
class AuthorizationDecision:
    status: AuthorizationStatus
    allowed_to_execute: bool
    requires_confirmation: bool
    effective_mode: EffectiveExecutionMode
    reason_code: str | None = None
    message: str = ""
    pending_proposal_id: str | None = None
    confirmation_id: str | None = None
    confirmation_prompt: str = ""

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["status"] = self.status.value
        d["effective_mode"] = self.effective_mode.value
        return d


@dataclass
class PendingAIProposal:
    """Single-use, session/catalog/target-bound proposal awaiting explicit confirmation."""

    proposal_id: str
    originating_request_id: str
    original_user_text: str
    session_id: str
    canonical_proposal: AIProposal
    validated_arguments: dict[str, Any]
    catalog_hash: str
    policy_revision: str
    confirmation_id: str
    target_evidence: str
    authorization_state: str
    created_at: str
    expires_at: str
    created_monotonic: float
    expires_monotonic: float
    consumed: bool = False
    cancelled: bool = False

    def is_expired(self, *, now_monotonic: float | None = None) -> bool:
        now = time.monotonic() if now_monotonic is None else now_monotonic
        return now > self.expires_monotonic

    def to_dict(self) -> dict[str, Any]:
        return {
            "proposal_id": self.proposal_id,
            "originating_request_id": self.originating_request_id,
            "session_id": self.session_id,
            "canonical_proposal": self.canonical_proposal.to_canonical_dict(),
            "validated_arguments": dict(self.validated_arguments),
            "catalog_hash": self.catalog_hash,
            "policy_revision": self.policy_revision,
            "confirmation_id": self.confirmation_id,
            "target_evidence": self.target_evidence,
            "authorization_state": self.authorization_state,
            "created_at": self.created_at,
            "expires_at": self.expires_at,
            "consumed": self.consumed,
            "cancelled": self.cancelled,
        }


@dataclass(frozen=True)
class StructuredGenerationReport:
    ok: bool
    raw_text: str = ""
    finish_reason: str | None = None
    attempts_used: int = 0
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    inference_duration_ms: float = 0.0
    server_rss_mb: float | None = None
    truncated: bool = False
    constrained_format: str = "json_schema"
    error_code: str | None = None
    message: str = ""


def build_proposal_json_schema(candidate_tool_ids: tuple[str, ...]) -> dict[str, Any]:
    """Build a compact JSON Schema compatible with llama-server b13171 strict json_schema mode."""
    tool_id_schema: dict[str, Any] = {"type": "string"}
    if candidate_tool_ids:
        tool_id_schema["enum"] = list(candidate_tool_ids)

    return {
        "type": "object",
        "properties": {
            "schema_version": {"type": "integer", "enum": [1]},
            "kind": {
                "type": "string",
                "enum": ["action", "clarification", "answer", "unsupported"],
            },
            "tool_id": tool_id_schema,
            "arguments": {"type": "object"},
            "question": {"type": "string"},
            "text": {"type": "string"},
            "reason": {"type": "string"},
        },
        "required": ["schema_version", "kind"],
        "additionalProperties": False,
    }


def make_proposal_id() -> str:
    return f"aip-{uuid.uuid4().hex[:12]}"
