"""Typed contracts for Part 7.5 TTS listening, pronunciation, and semantic evaluation."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass(frozen=True)
class ListeningCase:
    case_id: str
    source_text: str
    locale: str
    response_kind: str = "VERIFIED_SUCCESS"
    expected_semantic_facts: tuple[str, ...] = ()
    expected_pronunciation_targets: tuple[str, ...] = ()
    permitted_pronunciation_variants: tuple[str, ...] = ()
    prohibited_claims: tuple[str, ...] = ()
    difficulty: str = "standard"
    privacy_classification: str = "CLEAR"
    evaluation_split: str = "eval"


@dataclass(frozen=True)
class ListeningRating:
    case_id: str
    provider_id: str
    voice_id: str
    speed: float
    language_strategy: str
    intelligibility: int
    naturalness: int
    pronunciation: int
    pacing: int
    clarity: int
    heard_summary: str = ""
    notes: str = ""

    def average_score(self) -> float:
        return round(
            (self.intelligibility + self.naturalness + self.pronunciation + self.pacing + self.clarity) / 5.0,
            2,
        )


@dataclass(frozen=True)
class SemanticIntegrityResult:
    case_id: str
    passed: bool
    normalized_text: str
    missing_facts: tuple[str, ...] = ()
    prohibited_hits: tuple[str, ...] = ()
    negation_preserved: bool = True
    numbers_preserved: bool = True
    reason: str = ""


@dataclass(frozen=True)
class PronunciationEvalResult:
    case_id: str
    passed: bool
    spoken_text: str
    strategy: str
    matched_targets: tuple[str, ...] = ()
    unmapped_issues: tuple[str, ...] = ()


@dataclass(frozen=True)
class TtsEvaluationSummary:
    corpus_total: int
    semantic_passed: int
    semantic_total: int
    pronunciation_passed: int
    pronunciation_total: int
    listener_count: int
    rated_samples: int
    listening_status: str
    avg_intelligibility: float | None = None
    avg_naturalness: float | None = None
    failures: tuple[str, ...] = field(default=())

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["failures"] = list(self.failures)
        return d
