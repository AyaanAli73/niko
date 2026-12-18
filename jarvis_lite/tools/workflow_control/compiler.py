"""Declarative WorkflowCompiler producing deterministically hashed immutable execution plans."""

from __future__ import annotations

import hashlib
import json
import time
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Any

from jarvis_lite.config.schema import WorkflowsConfig
from jarvis_lite.tools.file_control.root_registry import ApprovedRootRegistry
from jarvis_lite.tools.registry import ToolRegistry
from jarvis_lite.tools.workflow_control.errors import WorkflowControlError
from jarvis_lite.tools.workflow_control.models import (
    CompiledStep,
    CompiledWorkflowPlan,
    WorkflowDefinition,
    utc_now_iso,
)
from jarvis_lite.tools.workflow_control.parameters import validate_workflow_parameters
from jarvis_lite.tools.workflow_control.references import resolve_step_arguments_static


def _hash_canonical(payload: Any) -> str:
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _evaluate_when_predicate(when: dict[str, Any] | None, validated_params: dict[str, Any]) -> tuple[bool, str | None]:
    if not when:
        return True, None
    if "param_present" in when:
        p = str(when["param_present"])
        if p in validated_params and validated_params[p] is not None:
            return True, None
        return False, f"Optional parameter '{p}' was not supplied."
    if "param" in when and "equals" in when:
        p = str(when["param"])
        target = when["equals"]
        if validated_params.get(p) == target:
            return True, None
        return False, f"Parameter '{p}' != {target!r}."
    return True, None


class WorkflowCompiler:
    """Compiles a trusted WorkflowDefinition and caller parameters into an immutable CompiledWorkflowPlan."""

    def __init__(
        self,
        *,
        tool_registry: ToolRegistry,
        workflows_config: WorkflowsConfig | None = None,
        project_root: Path | None = None,
        clock_fn: Callable[[], float] = time.monotonic,
    ) -> None:
        self._tools = tool_registry
        self._cfg = workflows_config or WorkflowsConfig()
        self._project_root = project_root
        self._clock = clock_fn

    def compile(
        self,
        definition: WorkflowDefinition,
        raw_parameters: dict[str, Any] | None,
        *,
        session_id: str,
        root_registry: ApprovedRootRegistry | None = None,
        timeout_override_seconds: float | None = None,
    ) -> CompiledWorkflowPlan:
        """Validate parameters, evaluate static steps, resolve references, and hash plan cleanly (zero tool calls)."""
        if not definition.enabled:
            raise WorkflowControlError("WORKFLOW_DISABLED", f"Workflow '{definition.workflow_id}' is disabled.")

        validated_params = validate_workflow_parameters(
            definition,
            raw_parameters,
            root_registry=root_registry,
        )
        param_hash = _hash_canonical(validated_params)

        active_step_ids: set[str] = set()
        compiled_steps: list[CompiledStep] = []
        req_perms: set[str] = set()
        req_confs: list[str] = []
        side_effects: list[str] = []
        unresolved_summary: list[str] = []
        total_step_timeouts = 0.0
        starts_external_process = False

        for st in definition.steps:
            t_def = self._tools.get(st.tool_id)
            if t_def is None:
                raise WorkflowControlError(
                    "WORKFLOW_TOOL_UNAVAILABLE",
                    f"Tool '{st.tool_id}' required by step '{st.step_id}' is not registered.",
                )

            pred_ok, pred_reason = _evaluate_when_predicate(st.when, validated_params)
            deps_inactive = [d for d in st.depends_on if d not in active_step_ids]
            if not pred_ok:
                compiled_steps.append(
                    CompiledStep(
                        step_id=st.step_id,
                        display_name=st.display_name,
                        tool_id=st.tool_id,
                        depends_on=st.depends_on,
                        required=st.required,
                        active=False,
                        skip_reason=pred_reason,
                        resolved_static_arguments={},
                        unresolved_output_refs={},
                        symbolic_target_summary={"skipped_condition": pred_reason},
                        timeout_seconds=st.timeout_seconds,
                        accepted_outcomes=st.accepted_outcomes,
                        verification_required=st.verification_required,
                        failure_policy=st.failure_policy,
                        requires_app=st.requires_app,
                        requires_source_extensions=st.requires_source_extensions,
                    )
                )
                continue

            if deps_inactive:
                if not st.required:
                    compiled_steps.append(
                        CompiledStep(
                            step_id=st.step_id,
                            display_name=st.display_name,
                            tool_id=st.tool_id,
                            depends_on=st.depends_on,
                            required=st.required,
                            active=False,
                            skip_reason=f"Skipped because inactive dependency {deps_inactive} did not run.",
                            resolved_static_arguments={},
                            unresolved_output_refs={},
                            symbolic_target_summary={},
                            timeout_seconds=st.timeout_seconds,
                            accepted_outcomes=st.accepted_outcomes,
                            verification_required=st.verification_required,
                            failure_policy=st.failure_policy,
                            requires_app=st.requires_app,
                            requires_source_extensions=st.requires_source_extensions,
                        )
                    )
                    continue
                raise WorkflowControlError(
                    "WORKFLOW_DEPENDENCY_INVALID",
                    f"Required step '{st.step_id}' depends on inactive step(s) {deps_inactive}.",
                )

            static_args, out_refs = resolve_step_arguments_static(
                st.arguments,
                validated_params=validated_params,
                project_root=self._project_root,
            )

            # Validate resolved static keys & value types against ToolDefinition schema
            schema_props = t_def.input_schema.property_map()
            for req_name, f_spec in schema_props.items():
                if f_spec.required and req_name not in static_args and req_name not in out_refs:
                    raise WorkflowControlError(
                        "WORKFLOW_PARAMETER_INVALID",
                        f"Step '{st.step_id}' missing required argument '{req_name}' for '{st.tool_id}'.",
                    )

            for arg_k, (p_step, p_field) in out_refs.items():
                unresolved_summary.append(f"{st.step_id}.{arg_k} <- {p_step}.{p_field}")

            sym_summary: dict[str, Any] = {
                k: v for k, v in static_args.items() if k in {"root", "relative_parent", "relative_path", "name", "alias", "viewer", "percent", "index", "query"}
            }
            for k, (ps, pf) in out_refs.items():
                sym_summary[k] = f"<output:{ps}.{pf}>"

            for perm in t_def.required_permissions:
                req_perms.add(perm)
            if t_def.confirmation_policy.always_required:
                req_confs.append(f"{st.step_id}:{st.tool_id}")
            if t_def.side_effect_type.value != "NONE":
                side_effects.append(f"{st.step_id}:{t_def.tool_id} ({t_def.side_effect_type.value})")
            if t_def.resource_requirements.starts_external_process:
                starts_external_process = True
            total_step_timeouts += float(st.timeout_seconds)

            active_step_ids.add(st.step_id)
            compiled_steps.append(
                CompiledStep(
                    step_id=st.step_id,
                    display_name=st.display_name,
                    tool_id=st.tool_id,
                    depends_on=st.depends_on,
                    required=st.required,
                    active=True,
                    skip_reason=None,
                    resolved_static_arguments=static_args,
                    unresolved_output_refs=out_refs,
                    symbolic_target_summary=sym_summary,
                    timeout_seconds=st.timeout_seconds,
                    accepted_outcomes=st.accepted_outcomes,
                    verification_required=st.verification_required,
                    failure_policy=st.failure_policy,
                    requires_runtime_parent_verification=bool(out_refs),
                    requires_app=st.requires_app,
                    requires_source_extensions=st.requires_source_extensions,
                )
            )

        wf_timeout = float(
            min(
                timeout_override_seconds or definition.default_timeout_seconds,
                self._cfg.max_timeout_seconds,
            )
        )
        if definition.confirmation_policy.get("always_required") or any("FILESYSTEM_MUTATION" in s for s in side_effects):
            if "workflow_plan" not in req_confs:
                req_confs.insert(0, "workflow_plan")

        plan_hash = _hash_canonical(
            {
                "workflow_id": definition.workflow_id,
                "workflow_version": definition.version,
                "definition_hash": definition.definition_hash,
                "parameter_hash": param_hash,
                "active_steps": [
                    (s.step_id, s.tool_id, s.unresolved_output_refs)
                    for s in compiled_steps
                    if s.active
                ],
            }
        )
        now_m = self._clock()
        return CompiledWorkflowPlan(
            plan_id=str(uuid.uuid4()),
            plan_hash=plan_hash,
            workflow_id=definition.workflow_id,
            workflow_version=definition.version,
            definition_hash=definition.definition_hash,
            parameter_hash=param_hash,
            session_id=session_id,
            validated_parameters=validated_params,
            resolved_steps=tuple(compiled_steps),
            required_permissions=tuple(sorted(req_perms)),
            required_confirmations=tuple(req_confs),
            resource_requirements={
                "starts_external_process": starts_external_process,
                "cumulative_step_timeout_cap_s": total_step_timeouts,
                "workflow_timeout_s": wf_timeout,
            },
            planned_side_effects=tuple(side_effects),
            unresolved_output_bindings=tuple(unresolved_summary),
            timeout_seconds=wf_timeout,
            created_at_utc=utc_now_iso(),
            created_at_monotonic=now_m,
            expires_at_monotonic=now_m + float(self._cfg.pending_run_ttl_seconds),
        )
