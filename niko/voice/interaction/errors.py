"""Canonical error codes for Phase 06 Part 6.4 voice normalization, clarification, and execution."""

from __future__ import annotations

from typing import Any

VOICE_INTERACTION_ERROR_CODES = frozenset(
    {
        "VOICE_ROUTING_DISABLED",
        "TRANSCRIPT_EMPTY",
        "TRANSCRIPT_INVALID",
        "TRANSCRIPT_REVIEW_REQUIRED",
        "TRANSCRIPT_RECOGNITION_UNCERTAIN",
        "TRANSCRIPT_NEGATION_DETECTED",
        "TRANSCRIPT_NUMBER_AMBIGUOUS",
        "TRANSCRIPT_LITERAL_AMBIGUOUS",
        "TRANSCRIPT_ALIAS_AMBIGUOUS",
        "TRANSCRIPT_UNSUPPORTED_SCRIPT",
        "TRANSCRIPT_INTENT_AMBIGUOUS",
        "VOICE_CONTEXT_STALE",
        "VOICE_CONFIRMATION_REQUIRED",
        "VOICE_CONFIRMATION_UNTRUSTED",
        "VOICE_PROPOSAL_EXPIRED",
        "VOICE_EXECUTION_BLOCKED",
        "VOICE_REQUEST_CANCELLED",
    }
)


class VoiceInteractionError(RuntimeError):
    """Typed exception for Part 6.4 transcript review, clarification, and trusted routing."""

    def __init__(
        self,
        error_code: str,
        message: str,
        *,
        remediation: str = "",
        details: dict[str, Any] | None = None,
    ) -> None:
        if error_code not in VOICE_INTERACTION_ERROR_CODES:
            raise ValueError(f"Unrecognized Part 6.4 voice interaction error code '{error_code}'.")
        super().__init__(message)
        self.error_code = error_code
        self.message = message
        self.remediation = remediation
        self.details = dict(details or {})

    @property
    def code(self) -> str:
        return self.error_code

    def to_dict(self) -> dict[str, Any]:
        return {
            "error_code": self.error_code,
            "message": self.message,
            "remediation": self.remediation,
            "details": self.details,
        }
