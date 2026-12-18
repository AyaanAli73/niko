"""Ephemeral verified workflow step result store and safe $ref resolver (Phase 09 Part 9.2)."""

from __future__ import annotations

from typing import Any

from jarvis_lite.agent.errors import AgentError
from jarvis_lite.agent.plan_schema import PlanStep, ResultReference
from jarvis_lite.tools.contracts import ActionResult

ALLOWED_REFERENCE_FIELDS: frozenset[str] = frozenset(
    {
        "url",
        "current_url",
        "title",
        "page_title",
        "video_title",
        "video_url",
        "result_title",
        "result_url",
        "file_path",
        "folder_path",
        "window_title",
        "window_handle",
        "app_name",
        "process_id",
        "text_length",
        "target_id",
        "target_label",
        "status",
        "outcome",
    }
)

BLOCKED_REFERENCE_ATTRS: frozenset[str] = frozenset(
    {
        "__class__",
        "__dict__",
        "__globals__",
        "__builtins__",
        "password",
        "secret",
        "token",
        "bearer",
        "cookie",
        "authorization",
        "api_key",
    }
)


def extract_safe_output_fields(result: ActionResult) -> dict[str, Any]:
    """Extract only allowlisted scalar fields from an ActionResult."""
    fields: dict[str, Any] = {
        "status": result.status.value,
        "outcome": result.outcome.value,
    }
    raw_data = result.observed_state if isinstance(result.observed_state, dict) else {}
    for key in ALLOWED_REFERENCE_FIELDS:
        if key in raw_data and key not in BLOCKED_REFERENCE_ATTRS:
            val = raw_data[key]
            if isinstance(val, (str, int, float, bool)) or val is None:
                fields[key] = val
    return fields


class EphemeralWorkflowResultStore:
    """In-memory job/plan-scoped store for verified step outputs."""

    def __init__(self, *, job_id: str, plan_id: str) -> None:
        self._job_id = job_id
        self._plan_id = plan_id
        self._outputs: dict[str, tuple[bool, dict[str, Any]]] = {}

    @property
    def job_id(self) -> str:
        return self._job_id

    @property
    def plan_id(self) -> str:
        return self._plan_id

    def record_step_output(self, step_id: str, *, verified: bool, fields: dict[str, Any]) -> None:
        safe_fields: dict[str, Any] = {}
        for k, v in fields.items():
            if k in ALLOWED_REFERENCE_FIELDS and k not in BLOCKED_REFERENCE_ATTRS:
                if isinstance(v, (str, int, float, bool)) or v is None:
                    safe_fields[k] = v
        self._outputs[step_id] = (bool(verified), safe_fields)

    def resolve_arguments(
        self,
        step: PlanStep,
        *,
        require_verified: bool = True,
        require_dep_edge: bool = True,
    ) -> dict[str, Any]:
        return self._resolve_value(
            step.arguments,
            step=step,
            require_verified=require_verified,
            require_dep_edge=require_dep_edge,
        )

    def _resolve_value(
        self,
        val: Any,
        *,
        step: PlanStep,
        require_verified: bool,
        require_dep_edge: bool,
    ) -> Any:
        if isinstance(val, str) and (val.startswith("$ref:") or "$ref:" in val):
            ref = ResultReference.parse(val)
            if require_dep_edge and ref.source_step_id not in step.depends_on:
                raise AgentError(
                    "REFERENCE_DEPENDENCY_MISSING",
                    f"Step '{step.step_id}' cannot resolve '{ref.raw_ref}' without dependency edge.",
                )
            if ref.field_name in BLOCKED_REFERENCE_ATTRS or ref.field_name not in ALLOWED_REFERENCE_FIELDS:
                raise AgentError(
                    "REFERENCE_FIELD_FORBIDDEN",
                    f"Reference field '{ref.field_name}' is not allowlisted.",
                )
            entry = self._outputs.get(ref.source_step_id)
            if entry is None:
                raise AgentError(
                    "REFERENCE_SOURCE_MISSING",
                    f"Source step '{ref.source_step_id}' has no recorded output.",
                )
            verified, fields = entry
            if require_verified and not verified:
                raise AgentError(
                    "REFERENCE_SOURCE_UNVERIFIED",
                    f"Source step '{ref.source_step_id}' is not verified.",
                )
            if ref.field_name not in fields:
                raise AgentError(
                    "REFERENCE_FIELD_MISSING",
                    f"Verified output of '{ref.source_step_id}' does not contain '{ref.field_name}'.",
                )
            return fields[ref.field_name]
        if isinstance(val, list):
            return [
                self._resolve_value(
                    item,
                    step=step,
                    require_verified=require_verified,
                    require_dep_edge=require_dep_edge,
                )
                for item in val
            ]
        if isinstance(val, dict):
            return {
                k: self._resolve_value(
                    v,
                    step=step,
                    require_verified=require_verified,
                    require_dep_edge=require_dep_edge,
                )
                for k, v in val.items()
            }
        return val

    def clear(self) -> None:
        self._outputs.clear()
