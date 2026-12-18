"""Typed contracts for reviewed voice transcripts, clarifications, confirmations, and pipeline results."""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any

from jarvis_lite.voice.normalization.models import NormalizedTranscript


def hash_canonical_arguments(arguments: dict[str, Any]) -> str:
    canonical = json.dumps(arguments, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class VoiceExecutionMode(str, Enum):
    PREVIEW_ONLY = "preview_only"
    REVIEW_AND_CONFIRM = "review_and_confirm"


class VoicePipelineStatus(str, Enum):
    PREVIEW_READY = "PREVIEW_READY"
    REVIEW_REQUIRED = "REVIEW_REQUIRED"
    CLARIFICATION_REQUIRED = "CLARIFICATION_REQUIRED"
    CONFIRMATION_REQUIRED = "CONFIRMATION_REQUIRED"
    EXECUTED = "EXECUTED"
    BLOCKED = "BLOCKED"
    NEGATED = "NEGATED"
    NO_SPEECH = "NO_SPEECH"
    CANCELLED = "CANCELLED"
    FAILED = "FAILED"
    UNSUPPORTED = "UNSUPPORTED"


@dataclass(frozen=True)
class VoiceClarificationPrompt:
    clarification_id: str
    category: str  # RECOGNITION_UNCERTAINTY | INTENT_AMBIGUITY | MISSING_TARGET | LITERAL_SPELLING | STALE_CONTEXT
    question: str
    candidates: tuple[str, ...] = ()
    preserved_slots: dict[str, Any] = field(default_factory=dict)
    transcript_id: str = ""
    revision: int = 1
    expires_at: str = ""

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["candidates"] = list(self.candidates)
        return d


@dataclass(frozen=True)
class VoiceProposal:
    proposal_id: str
    transcript_id: str
    revision: int
    tool_id: str | None
    command_id: str | None
    arguments: dict[str, Any]
    arguments_hash: str
    target_identity: str
    is_destructive: bool
    confirmation_prompt: str
    source_route_type: str
    dry_run: bool = False
    expires_monotonic: float = 0.0
    used_model_fallback: bool = False

    def to_safe_dict(self) -> dict[str, Any]:
        return {
            "proposal_id": self.proposal_id,
            "transcript_id": self.transcript_id,
            "revision": self.revision,
            "tool_id": self.tool_id,
            "command_id": self.command_id,
            "arguments": dict(self.arguments),
            "arguments_hash": self.arguments_hash,
            "target_identity": self.target_identity,
            "is_destructive": self.is_destructive,
            "confirmation_prompt": self.confirmation_prompt,
            "source_route_type": self.source_route_type,
            "dry_run": self.dry_run,
            "used_model_fallback": self.used_model_fallback,
        }


@dataclass
class VoiceConfirmationRecord:
    confirmation_id: str
    session_id: str
    transcript_id: str
    revision: int
    proposal_id: str
    tool_id: str
    arguments_hash: str
    target_identity: str
    request_generation: int
    created_monotonic: float
    expires_monotonic: float
    consumed: bool = False
    invalidated: bool = False
    confirmation_channel: str = "PENDING"  # TRUSTED_UI_BUTTON | TRUSTED_TYPED_CONFIRM | PENDING


@dataclass(frozen=True)
class ReviewedTranscript:
    transcript_id: str
    revision: int
    raw_text: str
    reviewed_text: str
    display_text: str
    normalized: NormalizedTranscript
    reviewed_by_user: bool = False
    user_corrected: bool = False
    invalidated_previous: bool = False
    capture_id: str = ""
    utterance_id: str = ""
    provider_id: str = ""

    def to_safe_dict(self, *, include_transcript_text: bool = False) -> dict[str, Any]:
        return {
            "transcript_id": self.transcript_id,
            "revision": self.revision,
            "reviewed_by_user": self.reviewed_by_user,
            "user_corrected": self.user_corrected,
            "invalidated_previous": self.invalidated_previous,
            "capture_id": self.capture_id,
            "utterance_id": self.utterance_id,
            "provider_id": self.provider_id,
            "normalized": self.normalized.to_safe_dict(include_transcript_text=include_transcript_text),
        }


@dataclass(frozen=True)
class VoicePipelineResult:
    request_id: str
    session_id: str
    status: VoicePipelineStatus
    execution_mode: VoiceExecutionMode
    reviewed_transcript: ReviewedTranscript | None = None
    proposal: VoiceProposal | None = None
    clarification: VoiceClarificationPrompt | None = None
    confirmation_id: str | None = None
    command_result: Any = None
    error_code: str | None = None
    message: str = ""
    warnings: tuple[str, ...] = ()
    routing_ms: float = 0.0
    executed: bool = False

    def to_safe_dict(self, *, include_transcript_text: bool = False) -> dict[str, Any]:
        return {
            "request_id": self.request_id,
            "session_id": self.session_id,
            "status": self.status.value,
            "execution_mode": self.execution_mode.value,
            "reviewed_transcript": (
                self.reviewed_transcript.to_safe_dict(include_transcript_text=include_transcript_text)
                if self.reviewed_transcript is not None
                else None
            ),
            "proposal": self.proposal.to_safe_dict() if self.proposal is not None else None,
            "clarification": self.clarification.to_dict() if self.clarification is not None else None,
            "confirmation_id": self.confirmation_id,
            "executed": self.executed,
            "error_code": self.error_code,
            "message": self.message,
            "warnings": list(self.warnings),
            "routing_ms": round(self.routing_ms, 3),
        }
