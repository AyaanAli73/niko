"""Typed multi-step plan contracts and strict JSON parser (Phase 09 Part 9.2)."""

from __future__ import annotations

import hashlib
import json
import math
import re
from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any

from jarvis_lite.agent.errors import AgentError

_STEP_ID_RE = re.compile(r"^[a-z][a-z0-9_]{0,31}$")
_REF_RE = re.compile(r"^\$ref:([a-z][a-z0-9_]{0,31})\.([a-z][a-z0-9_]{0,47})$")

FORBIDDEN_PLAN_KEYS: frozenset[str] = frozenset(
    {
        "approved",
        "auto_approve",
        "skip_confirmation",
        "bypass_confirmation",
        "bypass_security",
        "parallel_execution",
        "execution_timeout_seconds",
        "job_lifetime_seconds",
        "max_retries",
        "max_steps",
        "allow_automatic_model_execution",
        "permissions",
    }
)

ALLOWED_TOP_LEVEL_KEYS: frozenset[str] = frozenset(
    {
        "output_type",
        "goal",
        "steps",
        "clarification_question",
        "unsupported_reason",
    }
)

ALLOWED_STEP_KEYS: frozenset[str] = frozenset(
    {
        "step_id",
        "tool_id",
        "arguments",
        "depends_on",
        "expected_outcome",
        "description",
    }
)


class PlanOutputType(str, Enum):
    PLAN = "plan"
    CLARIFICATION = "clarification"
    UNSUPPORTED = "unsupported"


class PlanStepStatus(str, Enum):
    PENDING = "PENDING"
    RUNNING = "RUNNING"
    VERIFIED = "VERIFIED"
    FAILED = "FAILED"
    SKIPPED = "SKIPPED"
    CANCELLED = "CANCELLED"
    TIMED_OUT = "TIMED_OUT"


class WorkflowStatus(str, Enum):
    SUCCESS = "SUCCESS"
    PARTIAL_SUCCESS = "PARTIAL_SUCCESS"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"
    TIMED_OUT = "TIMED_OUT"
    CLARIFICATION_REQUIRED = "CLARIFICATION_REQUIRED"
    CONFIRMATION_REQUIRED = "CONFIRMATION_REQUIRED"
    UNSUPPORTED = "UNSUPPORTED"


@dataclass(frozen=True)
class ResultReference:
    raw_ref: str
    source_step_id: str
    field_name: str

    @classmethod
    def parse(cls, value: str) -> ResultReference:
        if not isinstance(value, str):
            raise AgentError("INVALID_RESULT_REFERENCE", "Result reference must be a string.")
        match = _REF_RE.match(value.strip())
        if not match:
            raise AgentError(
                "INVALID_RESULT_REFERENCE",
                f"Malformed result reference '{value}'. Expected '$ref:<step_id>.<field_name>'.",
            )
        src, fld = match.group(1), match.group(2)
        if "__" in fld or fld.startswith("_"):
            raise AgentError(
                "INVALID_RESULT_REFERENCE",
                f"Unsafe attribute reference '{fld}' is forbidden.",
            )
        return cls(raw_ref=value.strip(), source_step_id=src, field_name=fld)


def extract_references(obj: Any) -> list[ResultReference]:
    """Recursively collect all `$ref:...` strings inside step arguments."""
    refs: list[ResultReference] = []
    if isinstance(obj, str):
        if obj.startswith("$ref:") or "$ref:" in obj:
            refs.append(ResultReference.parse(obj))
    elif isinstance(obj, list):
        for item in obj:
            refs.extend(extract_references(item))
    elif isinstance(obj, dict):
        for val in obj.values():
            refs.extend(extract_references(val))
    return refs


@dataclass(frozen=True)
class PlanStep:
    step_id: str
    tool_id: str
    arguments: dict[str, Any] = field(default_factory=dict)
    depends_on: tuple[str, ...] = ()
    expected_outcome: str = ""
    description: str = ""
    timeout_seconds: float = 15.0
    requires_desktop_input: bool = True
    retry_eligible: bool = False
    confirmation_required: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "step_id": self.step_id,
            "tool_id": self.tool_id,
            "arguments": dict(self.arguments),
            "depends_on": list(self.depends_on),
            "expected_outcome": self.expected_outcome,
            "description": self.description,
            "timeout_seconds": self.timeout_seconds,
            "requires_desktop_input": self.requires_desktop_input,
            "retry_eligible": self.retry_eligible,
            "confirmation_required": self.confirmation_required,
        }


@dataclass(frozen=True)
class PlanProposal:
    output_type: PlanOutputType
    goal: str
    steps: tuple[PlanStep, ...] = ()
    clarification_question: str = ""
    unsupported_reason: str = ""
    planner_source: str = "deterministic"
    used_model: bool = False
    raw_json_digest: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "output_type": self.output_type.value,
            "goal": self.goal,
            "steps": [s.to_dict() for s in self.steps],
            "clarification_question": self.clarification_question,
            "unsupported_reason": self.unsupported_reason,
            "planner_source": self.planner_source,
            "used_model": self.used_model,
            "raw_json_digest": self.raw_json_digest,
        }


@dataclass(frozen=True)
class ValidatedPlan:
    plan_id: str
    job_id: str
    goal: str
    steps: tuple[PlanStep, ...]
    plan_digest: str
    planner_source: str
    used_model: bool
    requires_confirmation: bool
    confirmation_summary: str
    created_at_monotonic: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "plan_id": self.plan_id,
            "job_id": self.job_id,
            "goal": self.goal,
            "steps": [s.to_dict() for s in self.steps],
            "plan_digest": self.plan_digest,
            "planner_source": self.planner_source,
            "used_model": self.used_model,
            "requires_confirmation": self.requires_confirmation,
            "confirmation_summary": self.confirmation_summary,
        }


@dataclass(frozen=True)
class StepExecutionResult:
    step_id: str
    tool_id: str
    status: PlanStepStatus
    outcome: str
    attempts: int
    elapsed_ms: float
    verified: bool
    side_effect_possible: bool
    error_code: str | None = None
    safe_message: str = ""
    output_fields: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["status"] = self.status.value
        return d


@dataclass(frozen=True)
class WorkflowExecutionResult:
    plan_id: str
    job_id: str
    status: WorkflowStatus
    completed_steps: int
    total_steps: int
    step_results: tuple[StepExecutionResult, ...]
    elapsed_ms: float
    retries_used: int = 0
    cancelled: bool = False
    timed_out: bool = False
    error_code: str | None = None
    safe_message: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "plan_id": self.plan_id,
            "job_id": self.job_id,
            "status": self.status.value,
            "completed_steps": self.completed_steps,
            "total_steps": self.total_steps,
            "step_results": [r.to_dict() for r in self.step_results],
            "elapsed_ms": self.elapsed_ms,
            "retries_used": self.retries_used,
            "cancelled": self.cancelled,
            "timed_out": self.timed_out,
            "error_code": self.error_code,
            "safe_message": self.safe_message,
        }


def _reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in pairs:
        if k in out:
            raise AgentError("PLAN_INVALID_JSON", f"Duplicate JSON key '{k}' rejected.")
        out[k] = v
    return out


def _reject_non_finite(token: str) -> Any:
    raise AgentError("PLAN_INVALID_JSON", f"Non-finite JSON constant '{token}' rejected.")


def _check_depth(obj: Any, *, max_depth: int, depth: int = 1) -> None:
    if depth > max_depth:
        raise AgentError("PLAN_INVALID_JSON", f"JSON nesting exceeds max depth {max_depth}.")
    if isinstance(obj, dict):
        for v in obj.values():
            _check_depth(v, max_depth=max_depth, depth=depth + 1)
    elif isinstance(obj, list):
        for item in obj:
            _check_depth(item, max_depth=max_depth, depth=depth + 1)


def parse_plan_json(raw_text: str, *, max_depth: int = 8) -> dict[str, Any]:
    """Strictly parse a planner JSON object using stdlib json without fuzzy repair."""
    if not isinstance(raw_text, str) or not raw_text.strip():
        raise AgentError("PLAN_INVALID_JSON", "Empty plan JSON payload.")
    stripped = raw_text.strip()
    if not (stripped.startswith("{") and stripped.endswith("}")):
        raise AgentError("PLAN_INVALID_JSON", "Plan JSON must be a single JSON object without surrounding prose.")
    try:
        parsed = json.loads(
            stripped,
            object_pairs_hook=_reject_duplicate_keys,
            parse_constant=_reject_non_finite,
        )
    except AgentError:
        raise
    except json.JSONDecodeError as exc:
        raise AgentError("PLAN_INVALID_JSON", f"Malformed plan JSON: {exc.msg}.") from exc

    if not isinstance(parsed, dict):
        raise AgentError("PLAN_INVALID_JSON", "Plan root must be a JSON object.")
    _check_depth(parsed, max_depth=max_depth)
    return parsed


def build_plan_proposal_from_dict(
    payload: dict[str, Any],
    *,
    planner_source: str = "qwen_local",
    used_model: bool = True,
) -> PlanProposal:
    """Convert a parsed strict JSON dict into a typed PlanProposal."""
    if not isinstance(payload, dict):
        raise AgentError("PLAN_SCHEMA_ERROR", "Plan payload must be an object.")

    for key in payload:
        if key in FORBIDDEN_PLAN_KEYS:
            raise AgentError("FORBIDDEN_PLAN_OVERRIDE", f"Model/plan cannot specify forbidden key '{key}'.")
        if key not in ALLOWED_TOP_LEVEL_KEYS:
            raise AgentError("PLAN_SCHEMA_ERROR", f"Unknown top-level plan field '{key}'.")

    raw_type = payload.get("output_type")
    try:
        output_type = PlanOutputType(str(raw_type))
    except ValueError as exc:
        raise AgentError("PLAN_SCHEMA_ERROR", f"Invalid output_type '{raw_type}'.") from exc

    goal = str(payload.get("goal", "")).strip()
    clarification_question = str(payload.get("clarification_question", "")).strip()
    unsupported_reason = str(payload.get("unsupported_reason", "")).strip()

    raw_steps = payload.get("steps", [])
    if not isinstance(raw_steps, list):
        raise AgentError("PLAN_SCHEMA_ERROR", "'steps' must be a list.")

    parsed_steps: list[PlanStep] = []
    for idx, item in enumerate(raw_steps):
        if not isinstance(item, dict):
            raise AgentError("PLAN_SCHEMA_ERROR", f"Step {idx} must be an object.")
        for skey in item:
            if skey in FORBIDDEN_PLAN_KEYS:
                raise AgentError("FORBIDDEN_PLAN_OVERRIDE", f"Step cannot specify forbidden key '{skey}'.")
            if skey not in ALLOWED_STEP_KEYS:
                raise AgentError("PLAN_SCHEMA_ERROR", f"Unknown step field '{skey}' in step {idx}.")

        step_id = item.get("step_id")
        tool_id = item.get("tool_id")
        args = item.get("arguments", {})
        deps = item.get("depends_on", [])
        expected = item.get("expected_outcome", "")
        desc = item.get("description", "")

        if not isinstance(step_id, str) or not _STEP_ID_RE.match(step_id):
            raise AgentError("PLAN_SCHEMA_ERROR", f"Invalid step_id '{step_id}'.")
        if not isinstance(tool_id, str) or not tool_id.strip():
            raise AgentError("PLAN_SCHEMA_ERROR", f"Invalid tool_id in step '{step_id}'.")
        if not isinstance(args, dict):
            raise AgentError("PLAN_SCHEMA_ERROR", f"'arguments' must be an object in step '{step_id}'.")
        if not isinstance(deps, list) or not all(isinstance(d, str) for d in deps):
            raise AgentError("PLAN_SCHEMA_ERROR", f"'depends_on' must be a list of strings in step '{step_id}'.")

        # Validate any embedded $ref syntax eagerly
        extract_references(args)

        parsed_steps.append(
            PlanStep(
                step_id=step_id,
                tool_id=tool_id.strip(),
                arguments=dict(args),
                depends_on=tuple(deps),
                expected_outcome=str(expected).strip(),
                description=str(desc).strip(),
            )
        )

    if output_type == PlanOutputType.PLAN and not parsed_steps:
        raise AgentError("PLAN_SCHEMA_ERROR", "Plan output_type='plan' must include at least one step.")
    if output_type == PlanOutputType.CLARIFICATION and not clarification_question:
        raise AgentError("PLAN_SCHEMA_ERROR", "Clarification plan must include 'clarification_question'.")
    if output_type == PlanOutputType.UNSUPPORTED and not unsupported_reason:
        raise AgentError("PLAN_SCHEMA_ERROR", "Unsupported plan must include 'unsupported_reason'.")

    digest = hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()
    return PlanProposal(
        output_type=output_type,
        goal=goal,
        steps=tuple(parsed_steps),
        clarification_question=clarification_question,
        unsupported_reason=unsupported_reason,
        planner_source=planner_source,
        used_model=used_model,
        raw_json_digest=digest,
    )


def _is_finite_number(val: Any) -> bool:
    return isinstance(val, (int, float)) and not isinstance(val, bool) and math.isfinite(float(val))
