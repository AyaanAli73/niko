"""Typed data contracts for Part 6.4 Hindi and Hinglish transcript normalization."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from enum import Enum
from typing import Any


class DisplayMode(str, Enum):
    ORIGINAL = "original"
    ROMAN_HINDI = "roman_hindi"
    BILINGUAL = "bilingual"


class NormalizationStatus(str, Enum):
    NORMALIZED = "NORMALIZED"
    REVIEW_REQUIRED = "REVIEW_REQUIRED"
    CLARIFICATION_REQUIRED = "CLARIFICATION_REQUIRED"
    INVALID_TRANSCRIPT = "INVALID_TRANSCRIPT"
    NO_SPEECH = "NO_SPEECH"
    CANCELLED = "CANCELLED"
    UNSUPPORTED = "UNSUPPORTED"


class CriticalTokenCategory(str, Enum):
    INTENT_VERB = "INTENT_VERB"
    NEGATION = "NEGATION"
    APPLICATION_NAME = "APPLICATION_NAME"
    NUMERIC_VALUE = "NUMERIC_VALUE"
    RELATIVE_ADJUSTMENT = "RELATIVE_ADJUSTMENT"
    FILE_NAME = "FILE_NAME"
    DIRECTORY = "DIRECTORY"
    SEARCH_QUERY = "SEARCH_QUERY"
    URL = "URL"
    ORDINAL = "ORDINAL"
    CONTEXT_REFERENCE = "CONTEXT_REFERENCE"
    CONFIRMATION_WORD = "CONFIRMATION_WORD"
    DESTRUCTIVE_ACTION = "DESTRUCTIVE_ACTION"


@dataclass(frozen=True)
class UnicodeInspection:
    """Result of Unicode-aware normalization and character-safety inspection."""

    clean_text: str
    script_profile: str  # latin | devanagari | mixed | unknown
    has_latin: bool
    has_devanagari: bool
    has_unsupported_script: bool
    unsupported_chars: tuple[str, ...] = ()
    disallowed_control_chars: tuple[str, ...] = ()
    invisible_chars_stripped: int = 0
    devanagari_digits_present: bool = False


@dataclass(frozen=True)
class NormalizationToken:
    """Single lexical token retaining exact offsets in the normalized inspection view."""

    raw_value: str
    normalized_value: str
    start_offset: int
    end_offset: int
    script: str
    token_kind: str
    intent_token: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class LiteralSpan:
    """Protected literal substring (search query, filename, URL, typed content, personal name)."""

    kind: str  # search_query | typed_text | filename | url | email | quoted_literal
    raw_text: str
    protected_value: str
    start_offset: int
    end_offset: int
    quoted: bool = False
    spelling_candidates: tuple[str, ...] = ()
    review_required: bool = False

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["spelling_candidates"] = list(self.spelling_candidates)
        return d


@dataclass(frozen=True)
class CriticalToken:
    """High-impact command element requiring strict grounding and review provenance."""

    category: CriticalTokenCategory
    raw_token: str
    normalized_interpretation: str
    start_offset: int
    end_offset: int
    mapping_rule: str
    ambiguous: bool = False
    review_required: bool = False
    evidence: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["category"] = self.category.value
        d["evidence"] = list(self.evidence)
        return d


@dataclass(frozen=True)
class NormalizationEdit:
    """Auditable provenance entry for a single deterministic normalization step."""

    rule_id: str
    raw_span: str
    replacement: str
    start_offset: int
    end_offset: int
    reason: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class NormalizedTranscript:
    """Four-representation voice normalization outcome with immutable raw_text."""

    transcript_id: str
    revision: int
    raw_text: str
    display_text: str
    display_mode: DisplayMode
    canonical_command_text: str
    user_corrected_text: str | None
    normalized_tokens: tuple[NormalizationToken, ...]
    literal_spans: tuple[LiteralSpan, ...]
    extracted_slots: dict[str, Any]
    detected_intent_candidates: tuple[str, ...]
    critical_tokens: tuple[CriticalToken, ...]
    normalization_edits: tuple[NormalizationEdit, ...]
    language_hint: str
    script_profile: str
    recognition_quality_flags: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()
    review_required: bool = True
    is_negated: bool = False
    is_compound: bool = False
    is_confirmation_phrase: bool = False
    is_assistant_addressed: bool = False
    assistant_prefix: str | None = None
    status: NormalizationStatus = NormalizationStatus.REVIEW_REQUIRED
    error_code: str | None = None
    clarification_reason: str | None = None
    normalization_ms: float = 0.0

    def to_safe_dict(self, *, include_transcript_text: bool = False) -> dict[str, Any]:
        """Serialize metadata safely; redact spoken content unless UI review explicitly needs it."""
        return {
            "transcript_id": self.transcript_id,
            "revision": self.revision,
            "raw_text": self.raw_text if include_transcript_text else f"<redacted:{len(self.raw_text)} chars>",
            "display_text": self.display_text if include_transcript_text else f"<redacted:{len(self.display_text)} chars>",
            "display_mode": self.display_mode.value,
            "canonical_command_text": (
                self.canonical_command_text
                if include_transcript_text
                else f"<redacted:{len(self.canonical_command_text)} chars>"
            ),
            "user_corrected": self.user_corrected_text is not None,
            "token_count": len(self.normalized_tokens),
            "literal_span_count": len(self.literal_spans),
            "literal_spans": [sp.to_dict() for sp in self.literal_spans] if include_transcript_text else [],
            "extracted_slots": dict(self.extracted_slots) if include_transcript_text else {},
            "detected_intent_candidates": list(self.detected_intent_candidates),
            "critical_tokens": [ct.to_dict() for ct in self.critical_tokens] if include_transcript_text else [],
            "edit_count": len(self.normalization_edits),
            "language_hint": self.language_hint,
            "script_profile": self.script_profile,
            "recognition_quality_flags": list(self.recognition_quality_flags),
            "warnings": list(self.warnings),
            "review_required": self.review_required,
            "is_negated": self.is_negated,
            "is_compound": self.is_compound,
            "is_confirmation_phrase": self.is_confirmation_phrase,
            "is_assistant_addressed": self.is_assistant_addressed,
            "status": self.status.value,
            "error_code": self.error_code,
            "clarification_reason": self.clarification_reason,
            "normalization_ms": round(self.normalization_ms, 3),
        }
