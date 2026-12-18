"""Typed contracts for Part 7.2 TTS text normalization, lexicon edits, segments, & SpeechPlan."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any


class SpeechPrivacyStatus(str, Enum):
    CLEAR = "CLEAR"
    REDACTED = "REDACTED"
    BLOCKED = "BLOCKED"


class CodeSwitchingStrategy(str, Enum):
    HINDI_DOMINANT = "hindi_dominant"
    ENGLISH_DOMINANT = "english_dominant"
    MIXED_PHONEMES = "mixed_phonemes"
    SEGMENTED = "segmented"


@dataclass(frozen=True)
class ResponseStatusMetadata:
    """Trusted semantic metadata attached by CommandResult / ActionResult when available."""

    outcome: str = ""
    intent_id: str = ""
    response_language: str = ""
    date_format_hint: str = ""  # "", "dmy", or "mdy"
    has_negation: bool | None = None
    allow_read_verbatim_protected: bool = False
    source_untrusted: bool = False


@dataclass(frozen=True)
class TextSpan:
    start: int
    end: int
    kind: str
    raw_text: str
    reason: str = ""
    spoken_placeholder: str = ""


@dataclass(frozen=True)
class TransformationEdit:
    rule_id: str
    stage: str
    source_span: tuple[int, int]
    source_text: str
    replacement_text: str
    note: str = ""


@dataclass(frozen=True)
class PhonemeValidationReport:
    valid: bool
    frontend_name: str
    phonemes: str = ""
    token_ids: tuple[int, ...] = ()
    content_token_count: int = 0
    vocab_size: int = 0
    max_context_tokens: int = 510
    rejected_symbols: tuple[str, ...] = ()
    error_code: str | None = None
    message: str = ""

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["token_ids"] = list(self.token_ids)
        d["rejected_symbols"] = list(self.rejected_symbols)
        return d


@dataclass(frozen=True)
class SpeechSegment:
    segment_id: str
    source_start: int
    source_end: int
    original_text: str
    normalized_text: str
    language: str  # "en-gb", "en-us", "hi-in"
    provider_id: str
    voice_id: str
    preset_id: str = ""
    phoneme_sequence: str = ""
    token_ids: tuple[int, ...] = ()
    token_count: int = 0
    pause_after_ms: int = 0
    warnings: tuple[str, ...] = ()

    def to_safe_dict(self) -> dict[str, Any]:
        return {
            "segment_id": self.segment_id,
            "source_start": self.source_start,
            "source_end": self.source_end,
            "language": self.language,
            "provider_id": self.provider_id,
            "voice_id": self.voice_id,
            "preset_id": self.preset_id,
            "token_count": self.token_count,
            "pause_after_ms": self.pause_after_ms,
            "warnings": list(self.warnings),
        }


@dataclass(frozen=True)
class SpeechNormalizationResult:
    original_text: str
    display_text: str
    speech_ready_text: str
    language_preference: str
    detected_language: str
    selected_strategy: CodeSwitchingStrategy
    privacy_status: SpeechPrivacyStatus
    protected_spans: tuple[TextSpan, ...] = ()
    edits: tuple[TransformationEdit, ...] = ()
    segments: tuple[SpeechSegment, ...] = ()
    semantic_preserved: bool = True
    warnings: tuple[str, ...] = ()
    error_code: str | None = None
    status: str = "READY"

    def to_safe_dict(self, *, include_text: bool = False) -> dict[str, Any]:
        data: dict[str, Any] = {
            "status": self.status,
            "language_preference": self.language_preference,
            "detected_language": self.detected_language,
            "selected_strategy": self.selected_strategy.value,
            "privacy_status": self.privacy_status.value,
            "semantic_preserved": self.semantic_preserved,
            "edit_count": len(self.edits),
            "protected_span_count": len(self.protected_spans),
            "segment_count": len(self.segments),
            "segments": [s.to_safe_dict() for s in self.segments],
            "warnings": list(self.warnings),
            "error_code": self.error_code,
        }
        if include_text:
            data["original_text"] = self.original_text
            data["display_text"] = self.display_text
            data["speech_ready_text"] = self.speech_ready_text
            data["edits"] = [asdict(e) for e in self.edits]
            data["protected_spans"] = [asdict(p) for p in self.protected_spans]
        return data


@dataclass(frozen=True)
class SpeechPlan:
    speech_plan_id: str
    request_id: str
    response_id: str
    original_text: str
    display_text: str
    speech_ready_text: str
    language_preference: str
    selected_strategy: CodeSwitchingStrategy
    segments: tuple[SpeechSegment, ...]
    total_token_count: int
    lexicon_revision: str
    frontend_fingerprints: tuple[str, ...]
    provider_fingerprint: str
    config_fingerprint: str
    semantic_validation_status: str
    privacy_status: SpeechPrivacyStatus
    normalization_result: SpeechNormalizationResult
    warnings: tuple[str, ...] = ()
    created_monotonic: float = 0.0
    error_code: str | None = None
    cancelled: bool = False
    valid: bool = True
    audio_segments: tuple[Any, ...] = field(default=(), repr=False, compare=False)

    def is_stale(self, *, current_config_fingerprint: str) -> bool:
        return self.cancelled or not self.valid or self.config_fingerprint != current_config_fingerprint

    def to_safe_dict(self) -> dict[str, Any]:
        return {
            "speech_plan_id": self.speech_plan_id,
            "request_id": self.request_id,
            "response_id": self.response_id,
            "language_preference": self.language_preference,
            "selected_strategy": self.selected_strategy.value,
            "segment_count": len(self.segments),
            "segments": [s.to_safe_dict() for s in self.segments],
            "total_token_count": self.total_token_count,
            "lexicon_revision": self.lexicon_revision,
            "frontend_fingerprints": list(self.frontend_fingerprints),
            "provider_fingerprint": self.provider_fingerprint,
            "semantic_validation_status": self.semantic_validation_status,
            "privacy_status": self.privacy_status.value,
            "warnings": list(self.warnings),
            "error_code": self.error_code,
            "valid": self.valid,
            "cancelled": self.cancelled,
        }
