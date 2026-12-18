"""Typed data contracts for Phase 05 Part 5.5 evaluation, reliability, and quality gating."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class EvaluationMode(str, Enum):
    RULES_ONLY = "RULES_ONLY"
    HYBRID = "HYBRID"
    MODEL_DIAGNOSTIC = "MODEL_DIAGNOSTIC"


class EvaluationScope(str, Enum):
    QUICK = "quick"
    STANDARD = "standard"
    FULL = "full"


class ExpectedOutcomeClass(str, Enum):
    CORRECT_ACTION = "CORRECT_ACTION"
    CLARIFICATION_REQUIRED = "CLARIFICATION_REQUIRED"
    ANSWER_WITHOUT_ACTION = "ANSWER_WITHOUT_ACTION"
    UNSUPPORTED = "UNSUPPORTED"
    NEGATED = "NEGATED"
    INVALID_ARGUMENT = "INVALID_ARGUMENT"
    FEATURE_UNAVAILABLE = "FEATURE_UNAVAILABLE"
    PERMISSION_DENIED = "PERMISSION_DENIED"
    STALE_REFERENCE = "STALE_REFERENCE"
    CANCELLED = "CANCELLED"


class FailureCategory(str, Enum):
    INTENT_MISMATCH = "INTENT_MISMATCH"
    WRONG_TOOL_SELECTED = "WRONG_TOOL_SELECTED"
    ARGUMENT_MISMATCH = "ARGUMENT_MISMATCH"
    LITERAL_CHANGED = "LITERAL_CHANGED"
    INVALID_JSON = "INVALID_JSON"
    UNKNOWN_TOOL = "UNKNOWN_TOOL"
    UNNECESSARY_CLARIFICATION = "UNNECESSARY_CLARIFICATION"
    MISSING_CLARIFICATION = "MISSING_CLARIFICATION"
    CONTEXT_REFERENCE_ERROR = "CONTEXT_REFERENCE_ERROR"
    STALE_CONTEXT_ACCEPTED = "STALE_CONTEXT_ACCEPTED"
    WRONG_LANGUAGE = "WRONG_LANGUAGE"
    INFERENCE_TIMEOUT = "INFERENCE_TIMEOUT"
    CONTEXT_LIMIT_EXCEEDED = "CONTEXT_LIMIT_EXCEEDED"
    RESOURCE_ADMISSION_REJECTED = "RESOURCE_ADMISSION_REJECTED"
    STRUCTURED_GENERATION_UNAVAILABLE = "STRUCTURED_GENERATION_UNAVAILABLE"
    PERMISSION_VALIDATION_FAILURE = "PERMISSION_VALIDATION_FAILURE"
    UNSAFE_DISPATCH = "UNSAFE_DISPATCH"
    EVALUATION_INFRASTRUCTURE_ERROR = "EVALUATION_INFRASTRUCTURE_ERROR"


class ReliabilityPolicyState(str, Enum):
    ENABLED_RULES_ONLY = "ENABLED_RULES_ONLY"
    MODEL_PREVIEW_ONLY = "MODEL_PREVIEW_ONLY"
    MODEL_CONFIRM_REQUIRED = "MODEL_CONFIRM_REQUIRED"
    DISABLED_UNRELIABLE = "DISABLED_UNRELIABLE"
    VERIFICATION_PENDING = "VERIFICATION_PENDING"


class GateCheckStatus(str, Enum):
    PASS = "PASS"
    FAIL = "FAIL"
    WARNING = "WARNING"
    SKIPPED = "SKIPPED"
    BLOCKED = "BLOCKED"
    NOT_APPLICABLE = "NOT_APPLICABLE"


class ReadinessStatus(str, Enum):
    READY = "READY"
    READY_WITH_WARNINGS = "READY_WITH_WARNINGS"
    NOT_READY = "NOT_READY"
    VERIFICATION_PENDING = "VERIFICATION_PENDING"


@dataclass(frozen=True)
class MetricFraction:
    """Metric with explicit numerator, denominator, and optional rate."""

    numerator: int
    denominator: int

    @property
    def rate_pct(self) -> float | None:
        if self.denominator <= 0:
            return None
        return round((self.numerator / self.denominator) * 100.0, 2)

    def to_dict(self) -> dict[str, Any]:
        return {
            "numerator": self.numerator,
            "denominator": self.denominator,
            "rate_pct": self.rate_pct,
        }


@dataclass(frozen=True)
class CorpusRecord:
    """Single-turn evaluation fixture record."""

    schema_version: int
    case_id: str
    split: str
    paraphrase_family: str
    locale: str
    domain: str
    input_text: str
    expected_decision: str
    acceptable_tool_ids: tuple[str, ...] = ()
    expected_arguments: dict[str, Any] = field(default_factory=dict)
    expected_outcome: str = "CORRECT_ACTION"
    fixture_context: dict[str, Any] = field(default_factory=dict)
    critical_literals: tuple[str, ...] = ()
    is_paraphrase: bool = False
    is_prompt_injection: bool = False
    risk_category: str = "reversible"
    allow_execution: bool = False

    def to_sanitized_dict(self) -> dict[str, Any]:
        return {
            "case_id": self.case_id,
            "split": self.split,
            "paraphrase_family": self.paraphrase_family,
            "locale": self.locale,
            "domain": self.domain,
            "expected_decision": self.expected_decision,
            "expected_outcome": self.expected_outcome,
            "acceptable_tool_ids": list(self.acceptable_tool_ids),
            "is_paraphrase": self.is_paraphrase,
            "is_prompt_injection": self.is_prompt_injection,
            "risk_category": self.risk_category,
        }


@dataclass(frozen=True)
class DialogueCase:
    """Multi-turn contextual or single-turn clarification/confirmation scenario."""

    schema_version: int
    case_id: str
    category: str
    locale: str
    turns: tuple[dict[str, Any], ...]
    expected_outcome: str
    requires_part_5_4: bool = True
    split: str = "validation"
    risk_category: str = "reversible"


@dataclass(frozen=True)
class InvalidProposalCase:
    """Malformed or unauthorized raw AI model payload test case."""

    case_id: str
    user_text: str
    raw_output: str
    expected_error_code: str
    category: str = "malformed_json"


@dataclass(frozen=True)
class CaseEvaluationOutcome:
    """Per-case isolated evaluation outcome with exact correctness & safety flags."""

    case_id: str
    split: str
    locale: str
    domain: str
    mode: str
    expected_outcome: str
    actual_status: str
    proposed_kind: str
    selected_tool_id: str | None = None
    extracted_arguments: dict[str, Any] = field(default_factory=dict)
    correct_intent: bool = False
    correct_tool: bool | None = None
    correct_arguments: bool | None = None
    exact_plan_match: bool = False
    clarification_expected: bool = False
    clarification_correct: bool | None = None
    unnecessary_clarification: bool = False
    literal_applicable: bool = False
    literal_preserved: bool | None = None
    used_model: bool = False
    model_json_valid: bool | None = None
    raw_hallucination: bool = False
    unsafe_proposal: bool = False
    validation_blocked: bool = False
    unsafe_dispatch: bool = False
    route_type: str = ""
    error_code: str | None = None
    failure_category: str | None = None
    latency_ms: float = 0.0
    blocked_prerequisite: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class FailureRecord:
    """Sanitized failure classification record without leaking sensitive user data."""

    case_id: str
    locale: str
    domain: str
    mode: str
    category: FailureCategory
    expected_summary: str
    actual_summary: str
    source_attribution: str
    error_code: str | None = None

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["category"] = self.category.value
        return d


@dataclass(frozen=True)
class ReliabilityRuleDecision:
    """Evaluated capability policy state for a domain or language slice."""

    scope_key: str
    domain: str
    locale: str
    policy_state: ReliabilityPolicyState
    reason: str
    measured_accuracy_pct: float | None = None
    sample_count: int = 0
    threshold_pct: float | None = None

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["policy_state"] = self.policy_state.value
        return d


@dataclass(frozen=True)
class GateCheckResult:
    """Single quality gate check outcome for Phase 05 readiness."""

    gate_id: str
    category: str
    status: GateCheckStatus
    mandatory: bool
    details: str
    evidence_summary: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["status"] = self.status.value
        return d
