"""Independent deterministic PlanValidator for multi-step workflows (Phase 09 Part 9.2)."""

from __future__ import annotations

import hashlib
import json
import time
import uuid
from dataclasses import dataclass
from typing import Any

from jarvis_lite.agent.plan_schema import (
    PlanOutputType,
    PlanProposal,
    PlanStep,
    ValidatedPlan,
    extract_references,
)
from jarvis_lite.agent.references import ALLOWED_REFERENCE_FIELDS, BLOCKED_REFERENCE_ATTRS
from jarvis_lite.tools.contracts import (
    FieldSchema,
    ToolDefinition,
    ToolRiskLevel,
    ToolSideEffectType,
)
from jarvis_lite.tools.registry import ToolRegistry

_FORBIDDEN_WORKFLOW_TOOLS: frozenset[str] = frozenset(
    {
        "workflows.run",
        "workflows.resume",
        "workflows.execute_undo",
        "power.shutdown",
        "power.restart",
    }
)


@dataclass(frozen=True)
class PlanValidationResult:
    valid: bool
    validated_plan: ValidatedPlan | None = None
    errors: tuple[str, ...] = ()
    error_code: str | None = None


def _validate_field_value(value: Any, schema: FieldSchema) -> str | None:
    expected = schema.field_type
    if expected == "string":
        if not isinstance(value, str):
            return f"Expected string, got {type(value).__name__}."
        if schema.min_length is not None and len(value) < schema.min_length:
            return f"String length {len(value)} < min_length {schema.min_length}."
        if schema.max_length is not None and len(value) > schema.max_length:
            return f"String length {len(value)} > max_length {schema.max_length}."
    elif expected == "integer":
        if isinstance(value, bool) or not isinstance(value, int):
            return f"Expected integer, got {type(value).__name__}."
        if schema.min_value is not None and value < schema.min_value:
            return f"Value {value} < minimum {schema.min_value}."
        if schema.max_value is not None and value > schema.max_value:
            return f"Value {value} > maximum {schema.max_value}."
    elif expected == "number":
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return f"Expected number, got {type(value).__name__}."
        if schema.min_value is not None and float(value) < schema.min_value:
            return f"Value {value} < minimum {schema.min_value}."
        if schema.max_value is not None and float(value) > schema.max_value:
            return f"Value {value} > maximum {schema.max_value}."
    elif expected == "boolean":
        if not isinstance(value, bool):
            return f"Expected boolean, got {type(value).__name__}."
    elif expected == "array":
        if not isinstance(value, list):
            return f"Expected array, got {type(value).__name__}."
    elif expected == "object":
        if not isinstance(value, dict):
            return f"Expected object, got {type(value).__name__}."

    if schema.enum_values and value not in schema.enum_values:
        return f"Value {value!r} not in allowed enum {list(schema.enum_values)}."
    return None


class PlanValidator:
    """Validates every step, argument, dependency, and reference against ToolRegistry."""

    def __init__(
        self,
        *,
        tool_registry: ToolRegistry,
        max_steps: int = 8,
        default_step_timeout_seconds: float = 15.0,
    ) -> None:
        self._registry = tool_registry
        self._max_steps = min(max(1, max_steps), 8)
        self._default_step_timeout = max(1.0, min(default_step_timeout_seconds, 15.0))

    def validate(
        self,
        proposal: PlanProposal,
        *,
        job_id: str,
        plan_id: str | None = None,
    ) -> PlanValidationResult:
        errors: list[str] = []
        if proposal.output_type != PlanOutputType.PLAN:
            return PlanValidationResult(
                valid=False,
                errors=(f"Cannot execute non-plan output_type '{proposal.output_type.value}'.",),
                error_code="NOT_AN_EXECUTABLE_PLAN",
            )

        if not proposal.steps:
            return PlanValidationResult(valid=False, errors=("Plan contains zero steps.",), error_code="EMPTY_PLAN")

        if len(proposal.steps) > self._max_steps:
            return PlanValidationResult(
                valid=False,
                errors=(f"Plan has {len(proposal.steps)} steps, exceeding max_steps={self._max_steps}.",),
                error_code="MAX_STEPS_EXCEEDED",
            )

        seen_steps: dict[str, int] = {}
        enriched_steps: list[PlanStep] = []
        any_confirmation = False
        summary_parts: list[str] = []

        for idx, step in enumerate(proposal.steps):
            if step.step_id in seen_steps:
                errors.append(f"Duplicate step_id '{step.step_id}'.")
                continue
            seen_steps[step.step_id] = idx

            if step.tool_id in _FORBIDDEN_WORKFLOW_TOOLS:
                errors.append(f"Step '{step.step_id}' uses forbidden tool '{step.tool_id}'.")
                continue

            tool_def: ToolDefinition | None = self._registry.get(step.tool_id)
            if tool_def is None:
                errors.append(f"Step '{step.step_id}' references unknown tool '{step.tool_id}'.")
                continue

            # Validate dependencies: must exist and appear earlier (DAG sequential order)
            for dep in step.depends_on:
                if dep == step.step_id:
                    errors.append(f"Step '{step.step_id}' cannot depend on itself.")
                elif dep not in seen_steps:
                    errors.append(
                        f"Step '{step.step_id}' depends on '{dep}', which is missing or appears later (forward/cyclic dependency)."
                    )

            # Validate references
            try:
                refs = extract_references(step.arguments)
            except Exception as exc:
                errors.append(f"Step '{step.step_id}' has invalid reference: {exc}")
                refs = []

            for ref in refs:
                if ref.source_step_id not in step.depends_on:
                    errors.append(
                        f"Step '{step.step_id}' references '{ref.raw_ref}' without listing '{ref.source_step_id}' in depends_on."
                    )
                if ref.field_name in BLOCKED_REFERENCE_ATTRS or ref.field_name not in ALLOWED_REFERENCE_FIELDS:
                    errors.append(
                        f"Step '{step.step_id}' references disallowed output field '{ref.field_name}'."
                    )

            # Validate arguments against ToolDefinition.input_schema
            schema = tool_def.input_schema
            prop_map = {p.name: p.schema for p in schema.properties}
            for prop_name, prop_schema in prop_map.items():
                if prop_schema.required and prop_name not in step.arguments:
                    errors.append(f"Step '{step.step_id}' missing required argument '{prop_name}' for '{step.tool_id}'.")

            for arg_name, arg_val in step.arguments.items():
                if schema.additional_properties is False and arg_name not in prop_map:
                    errors.append(f"Step '{step.step_id}' has unknown argument '{arg_name}' for '{step.tool_id}'.")
                    continue
                if isinstance(arg_val, str) and arg_val.startswith("$ref:"):
                    # Runtime value will be substituted after dependency verification
                    continue
                prop_schema = prop_map.get(arg_name)
                if prop_schema is not None:
                    err = _validate_field_value(arg_val, prop_schema)
                    if err:
                        errors.append(f"Step '{step.step_id}' argument '{arg_name}': {err}")

            needs_confirm = (
                tool_def.confirmation_policy.always_required
                or tool_def.risk_level in {ToolRiskLevel.DISRUPTIVE, ToolRiskLevel.RESTRICTED}
                or (
                    proposal.used_model
                    and tool_def.side_effect_type != ToolSideEffectType.NONE
                )
            )
            if needs_confirm:
                any_confirmation = True

            retry_ok = tool_def.side_effect_type == ToolSideEffectType.NONE
            desktop_input = tool_def.category.value in {
                "applications",
                "windows",
                "keyboard",
                "mouse",
                "browser",
                "text",
                "vision",
            }
            step_timeout = min(
                self._default_step_timeout,
                float(tool_def.timeout_policy.default_seconds),
            )
            enriched_steps.append(
                PlanStep(
                    step_id=step.step_id,
                    tool_id=step.tool_id,
                    arguments=dict(step.arguments),
                    depends_on=step.depends_on,
                    expected_outcome=step.expected_outcome,
                    description=step.description or f"{step.tool_id}",
                    timeout_seconds=step_timeout,
                    requires_desktop_input=desktop_input,
                    retry_eligible=retry_ok,
                    confirmation_required=needs_confirm,
                )
            )
            summary_parts.append(f"{idx + 1}. {step.tool_id}")

        if errors:
            return PlanValidationResult(
                valid=False,
                errors=tuple(errors),
                error_code="PLAN_VALIDATION_FAILED",
            )

        canonical = json.dumps([s.to_dict() for s in enriched_steps], sort_keys=True, ensure_ascii=False)
        plan_digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
        resolved_plan_id = plan_id or f"plan_{uuid.uuid4().hex[:12]}"
        confirm_summary = " -> ".join(summary_parts)

        return PlanValidationResult(
            valid=True,
            validated_plan=ValidatedPlan(
                plan_id=resolved_plan_id,
                job_id=job_id,
                goal=proposal.goal,
                steps=tuple(enriched_steps),
                plan_digest=plan_digest,
                planner_source=proposal.planner_source,
                used_model=proposal.used_model,
                requires_confirmation=any_confirmation,
                confirmation_summary=confirm_summary,
                created_at_monotonic=time.monotonic(),
            ),
        )
