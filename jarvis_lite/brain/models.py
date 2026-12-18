"""Typed data contracts for the Phase 05 Part 5.1 deterministic command router."""

from __future__ import annotations

import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class RoutingDecisionStatus(str, Enum):
    MATCHED = "MATCHED"
    CLARIFICATION_REQUIRED = "CLARIFICATION_REQUIRED"
    NEGATED = "NEGATED"
    INVALID_ARGUMENT = "INVALID_ARGUMENT"
    AMBIGUOUS = "AMBIGUOUS"
    UNSUPPORTED = "UNSUPPORTED"
    FEATURE_UNAVAILABLE = "FEATURE_UNAVAILABLE"
    FALLBACK_REQUIRED = "FALLBACK_REQUIRED"
    CANCELLED = "CANCELLED"
    INTERNAL_ERROR = "INTERNAL_ERROR"


class RouteType(str, Enum):
    DETERMINISTIC_RULE = "DETERMINISTIC_RULE"
    EXISTING_COMMAND = "EXISTING_COMMAND"
    SESSION_CONTROL = "SESSION_CONTROL"
    CLARIFICATION = "CLARIFICATION"
    FUTURE_LOCAL_MODEL = "FUTURE_LOCAL_MODEL"
    NO_ACTION = "NO_ACTION"


class MatchConfidenceClass(str, Enum):
    EXACT = "EXACT"
    STRONG_RULE_MATCH = "STRONG_RULE_MATCH"
    INCOMPLETE_MATCH = "INCOMPLETE_MATCH"
    AMBIGUOUS = "AMBIGUOUS"
    NO_MATCH = "NO_MATCH"


class TokenKind(str, Enum):
    COMMAND_WORD = "COMMAND_WORD"
    ALIAS = "ALIAS"
    NUMBER = "NUMBER"
    QUOTED_LITERAL = "QUOTED_LITERAL"
    URL = "URL"
    PATH = "PATH"
    PUNCTUATION = "PUNCTUATION"
    UNCLASSIFIED = "UNCLASSIFIED"


class SemanticAction(str, Enum):
    OPEN = "OPEN"
    CLOSE = "CLOSE"
    SEARCH = "SEARCH"
    PLAY = "PLAY"
    PAUSE = "PAUSE"
    RESUME = "RESUME"
    STOP = "STOP"
    CREATE = "CREATE"
    RENAME = "RENAME"
    TYPE = "TYPE"
    READ = "READ"
    APPEND = "APPEND"
    EDIT = "EDIT"
    SHOW = "SHOW"
    SET = "SET"
    INCREASE = "INCREASE"
    DECREASE = "DECREASE"
    MUTE = "MUTE"
    UNMUTE = "UNMUTE"
    FOCUS = "FOCUS"
    MINIMIZE = "MINIMIZE"
    MAXIMIZE = "MAXIMIZE"
    RESTORE = "RESTORE"
    NAVIGATE = "NAVIGATE"
    RUN = "RUN"
    PREVIEW = "PREVIEW"
    STATUS = "STATUS"


@dataclass(frozen=True)
class TokenSpan:
    """Single lexical span preserving original offsets."""

    raw_value: str
    normalized_value: str
    start_offset: int
    end_offset: int
    token_kind: TokenKind

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["token_kind"] = self.token_kind.value
        return d


@dataclass(frozen=True)
class QuotedSpan:
    """Preserved literal substring bounded by matching quotes."""

    raw_with_quotes: str
    literal_value: str
    start_offset: int
    end_offset: int
    quote_char: str


@dataclass(frozen=True)
class NormalizedCommand:
    """Separation between immutable original_text and normalized command grammar."""

    original_text: str
    command_representation: str
    masked_representation: str
    quoted_literals: tuple[QuotedSpan, ...] = ()
    assistant_prefix: str | None = None
    locale_hint: str = "hinglish"
    dry_run: bool = False
    tokens: tuple[TokenSpan, ...] = ()
    warnings: tuple[str, ...] = ()


@dataclass(frozen=True)
class ToolProposal:
    """Proposed validated ToolRegistry invocation (not yet executed)."""

    tool_id: str
    arguments: dict[str, Any] = field(default_factory=dict)
    dry_run: bool = False
    schema_version: int = 1
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "tool_id": self.tool_id,
            "arguments": dict(self.arguments),
            "dry_run": self.dry_run,
            "metadata": dict(self.metadata),
        }


@dataclass(frozen=True)
class ClarificationRequest:
    """Structured prompt emitted when an instruction is ambiguous or incomplete."""

    clarification_id: str
    originating_request_id: str
    missing_slots: tuple[str, ...] = ()
    conflicting_slots: tuple[str, ...] = ()
    question: str = ""
    permitted_candidates: tuple[str, ...] = ()
    session_id: str = ""
    expires_at: str = field(default_factory=utc_now_iso)

    def to_dict(self) -> dict[str, Any]:
        return {
            "clarification_id": self.clarification_id,
            "originating_request_id": self.originating_request_id,
            "missing_slots": list(self.missing_slots),
            "conflicting_slots": list(self.conflicting_slots),
            "question": self.question,
            "permitted_candidates": list(self.permitted_candidates),
            "session_id": self.session_id,
            "expires_at": self.expires_at,
        }


@dataclass(frozen=True)
class MatchEvidence:
    """Explainable deterministic match classification without fake probabilities."""

    confidence_class: MatchConfidenceClass
    verb_matched: bool = False
    alias_matched: bool = False
    target_present: bool = False
    numeric_valid: bool = True
    full_grammar_matched: bool = False
    no_conflict: bool = True
    tool_exists: bool = False
    reasons: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["confidence_class"] = self.confidence_class.value
        d["reasons"] = list(self.reasons)
        return d


@dataclass(frozen=True)
class RoutingRequest:
    """Untrusted text or voice-transcript routing request."""

    original_text: str
    input_source: str = "CLI_INTERACTIVE"
    locale_hint: str = "hinglish"
    dry_run: bool = False
    request_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    received_at: str = field(default_factory=utc_now_iso)
    structured_json_payload: dict[str, Any] | None = None
    session_id: str = ""
    recognition_confidence: float | None = None
    recognition_uncertain: bool = False
    cancellation_token: Any | None = None


@dataclass(frozen=True)
class RoutingDecision:
    """Deterministic outcome produced without executing side effects."""

    request_id: str
    status: RoutingDecisionStatus
    route_type: RouteType
    intent_id: str | None = None
    matched_rule_id: str | None = None
    tool_proposal: ToolProposal | None = None
    existing_command_id: str | None = None
    existing_command_args: tuple[str, ...] = ()
    existing_command_flags: tuple[str, ...] = ()
    clarification: ClarificationRequest | None = None
    evidence: MatchEvidence | None = None
    warnings: tuple[str, ...] = ()
    error_code: str | None = None
    message: str = ""
    duration_ms: float = 0.0
    executed: bool = False
    suggestions: tuple[str, ...] = ()
    locale_detected: str = "unknown"

    def to_dict(self) -> dict[str, Any]:
        return {
            "request_id": self.request_id,
            "status": self.status.value,
            "route_type": self.route_type.value,
            "intent_id": self.intent_id,
            "matched_rule_id": self.matched_rule_id,
            "tool_proposal": self.tool_proposal.to_dict() if self.tool_proposal else None,
            "existing_command_id": self.existing_command_id,
            "existing_command_args": list(self.existing_command_args),
            "existing_command_flags": list(self.existing_command_flags),
            "clarification": self.clarification.to_dict() if self.clarification else None,
            "evidence": self.evidence.to_dict() if self.evidence else None,
            "warnings": list(self.warnings),
            "error_code": self.error_code,
            "message": self.message,
            "duration_ms": self.duration_ms,
            "executed": False,
            "suggestions": list(self.suggestions),
            "locale_detected": self.locale_detected,
        }
