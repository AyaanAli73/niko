"""Declarative parameter, verified step-output, and trusted starter-template reference handling."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from jarvis_lite.tools.workflow_control.errors import WorkflowControlError
from jarvis_lite.tools.workflow_control.templates import is_known_template_id, load_trusted_template

# Strict explicit allowlist of verified observed_state output fields consumable by later steps
ALLOWED_STEP_OUTPUT_FIELDS: dict[str, dict[str, str]] = {
    "files.create_folder": {"root": "string", "relative_path": "string"},
    "files.create_file": {"root": "string", "relative_path": "string"},
    "files.create_text": {"root": "string", "relative_path": "string", "resulting_size_bytes": "integer"},
    "files.initialize_text": {"root": "string", "relative_path": "string", "resulting_size_bytes": "integer"},
    "files.append_text": {"root": "string", "relative_path": "string", "resulting_size_bytes": "integer"},
    "files.rename_file": {"root": "string", "relative_path": "string"},
    "files.rename_folder": {"root": "string", "relative_path": "string"},
    "files.find": {"snapshot_id": "string", "returned_count": "integer"},
    "documents.open": {"document_id": "string", "root_id": "string", "relative_path": "string", "viewer_app_id": "string"},
    "apps.open": {"app_id": "string", "launched_pid": "integer"},
}


def inspect_reference_value(value: Any) -> tuple[str, Any]:
    """Classify an argument value as ('literal'|'param'|'output'|'template', detail)."""
    if isinstance(value, dict):
        keys = set(value.keys())
        if keys == {"$param"}:
            pname = value["$param"]
            if not isinstance(pname, str) or not pname.strip():
                raise WorkflowControlError("WORKFLOW_DEFINITION_INVALID", "Invalid $param reference.")
            return "param", pname.strip()
        if keys == {"$output"}:
            out_spec = value["$output"]
            if not isinstance(out_spec, dict) or set(out_spec.keys()) != {"step", "field"}:
                raise WorkflowControlError("WORKFLOW_OUTPUT_REFERENCE_INVALID", "$output must have {'step', 'field'}.")
            st, fld = out_spec.get("step"), out_spec.get("field")
            if not isinstance(st, str) or not st.strip() or not isinstance(fld, str) or not fld.strip():
                raise WorkflowControlError("WORKFLOW_OUTPUT_REFERENCE_INVALID", "$output step and field must be strings.")
            return "output", (st.strip(), fld.strip())
        if keys == {"$template"}:
            tid = value["$template"]
            if not isinstance(tid, str) or not is_known_template_id(tid):
                raise WorkflowControlError(
                    "WORKFLOW_DEFINITION_INVALID",
                    f"Unknown or untrusted $template reference '{tid}'.",
                )
            return "template", tid
        raise WorkflowControlError(
            "WORKFLOW_DEFINITION_INVALID",
            f"Unsupported nested object keys {sorted(keys)} inside step arguments.",
        )
    if isinstance(value, list):
        raise WorkflowControlError("WORKFLOW_DEFINITION_INVALID", "Lists are not allowed in declarative tool arguments.")
    return "literal", value


def resolve_step_arguments_static(
    raw_args: dict[str, Any],
    *,
    validated_params: dict[str, Any],
    project_root: Path | None = None,
) -> tuple[dict[str, Any], dict[str, tuple[str, str]]]:
    """Resolve $param and $template references cleanly; preserve $output refs for runtime step binding."""
    static_args: dict[str, Any] = {}
    output_refs: dict[str, tuple[str, str]] = {}

    for arg_name, raw_val in raw_args.items():
        kind, detail = inspect_reference_value(raw_val)
        if kind == "literal":
            if raw_val is not None:
                static_args[arg_name] = raw_val
        elif kind == "param":
            if detail in validated_params and validated_params[detail] is not None:
                static_args[arg_name] = validated_params[detail]
        elif kind == "template":
            static_args[arg_name] = load_trusted_template(detail, project_root=project_root)
        elif kind == "output":
            output_refs[arg_name] = detail

    return static_args, output_refs


def resolve_runtime_output_bindings(
    static_args: dict[str, Any],
    output_refs: dict[str, tuple[str, str]],
    *,
    verified_outputs_by_step: dict[str, tuple[str, dict[str, Any]]],
) -> dict[str, Any]:
    """Bind verified earlier step outputs into the target step's arguments cleanly."""
    resolved = dict(static_args)
    for arg_name, (producer_step, field_name) in output_refs.items():
        if producer_step not in verified_outputs_by_step:
            raise WorkflowControlError(
                "WORKFLOW_OUTPUT_REFERENCE_INVALID",
                f"Step output '{producer_step}.{field_name}' is unavailable because '{producer_step}' did not produce verified output.",
            )
        producer_tool_id, obs_state = verified_outputs_by_step[producer_step]
        allowed_fields = ALLOWED_STEP_OUTPUT_FIELDS.get(producer_tool_id, {})
        if field_name not in allowed_fields:
            raise WorkflowControlError(
                "WORKFLOW_OUTPUT_REFERENCE_INVALID",
                f"Output field '{field_name}' is not allowlisted for tool '{producer_tool_id}'.",
            )
        if field_name not in obs_state or obs_state[field_name] is None:
            raise WorkflowControlError(
                "WORKFLOW_OUTPUT_REFERENCE_INVALID",
                f"Producer step '{producer_step}' did not observe output field '{field_name}'.",
            )
        resolved[arg_name] = obs_state[field_name]
    return resolved
