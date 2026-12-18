"""Typed workflow parameter validation and missing-parameter clarification helpers."""

from __future__ import annotations

import re
from typing import Any

from jarvis_lite.tools.file_control.mutations.errors import FileMutationError
from jarvis_lite.tools.file_control.mutations.filename_validator import (
    validate_single_component_name,
)
from jarvis_lite.tools.file_control.root_registry import ApprovedRootRegistry
from jarvis_lite.tools.workflow_control.errors import WorkflowControlError
from jarvis_lite.tools.workflow_control.models import (
    WorkflowDefinition,
    WorkflowParameter,
    WorkflowParameterType,
)

_FORBIDDEN_EXPR_RE = re.compile(r"(\{\{|\}\}|\$\{|__import__|eval\s*\(|exec\s*\()")


def _check_literal_safety(val: str, *, name: str) -> None:
    if "\x00" in val:
        raise WorkflowControlError("WORKFLOW_PARAMETER_INVALID", f"Parameter '{name}' contains NUL byte.")
    if _FORBIDDEN_EXPR_RE.search(val):
        raise WorkflowControlError(
            "WORKFLOW_PARAMETER_INVALID",
            f"Parameter '{name}' contains disallowed template or code-like syntax.",
        )


def validate_single_parameter(
    param: WorkflowParameter,
    raw_value: Any,
    *,
    root_registry: ApprovedRootRegistry | None = None,
) -> Any:
    """Validate one caller parameter cleanly without mutating permissions or types."""
    if raw_value is None:
        if param.default is not None:
            raw_value = param.default
        elif param.required:
            prompt = param.prompt_text or f"Sir, '{param.name}' ki value kya rakhni hai?"
            raise WorkflowControlError(
                "WORKFLOW_PARAMETER_MISSING",
                prompt,
                details={"missing_parameter": param.name, "prompt_text": prompt},
            )
        else:
            return None

    vt = param.value_type

    if vt == WorkflowParameterType.BOOLEAN:
        if not isinstance(raw_value, bool):
            raise WorkflowControlError("WORKFLOW_PARAMETER_INVALID", f"Parameter '{param.name}' must be a boolean.")
        return raw_value

    if vt == WorkflowParameterType.INTEGER:
        if isinstance(raw_value, bool) or not isinstance(raw_value, int):
            raise WorkflowControlError("WORKFLOW_PARAMETER_INVALID", f"Parameter '{param.name}' must be an integer.")
        if param.minimum is not None and raw_value < int(param.minimum):
            raise WorkflowControlError("WORKFLOW_PARAMETER_INVALID", f"Parameter '{param.name}' must be >= {param.minimum}.")
        if param.maximum is not None and raw_value > int(param.maximum):
            raise WorkflowControlError("WORKFLOW_PARAMETER_INVALID", f"Parameter '{param.name}' must be <= {param.maximum}.")
        return raw_value

    if not isinstance(raw_value, str):
        raise WorkflowControlError("WORKFLOW_PARAMETER_INVALID", f"Parameter '{param.name}' must be a string.")

    _check_literal_safety(raw_value, name=param.name)
    max_len = param.max_length or 256
    if len(raw_value) > max_len:
        raise WorkflowControlError(
            "WORKFLOW_PARAMETER_INVALID",
            f"Parameter '{param.name}' exceeds max length {max_len}.",
        )

    if vt == WorkflowParameterType.STRING:
        val = raw_value.strip()
        if not val and param.required:
            raise WorkflowControlError("WORKFLOW_PARAMETER_INVALID", f"Parameter '{param.name}' cannot be blank.")
        return val or None

    if vt == WorkflowParameterType.ENUM:
        norm = raw_value.strip().lower()
        allowed_map = {str(v).lower(): v for v in param.allowed_values}
        if norm not in allowed_map:
            raise WorkflowControlError(
                "WORKFLOW_PARAMETER_INVALID",
                f"Parameter '{param.name}' must be one of {list(param.allowed_values)}.",
            )
        return allowed_map[norm]

    if vt in {WorkflowParameterType.SAFE_FILENAME, WorkflowParameterType.SAFE_FOLDER_NAME}:
        lbl = "folder name" if vt == WorkflowParameterType.SAFE_FOLDER_NAME else "filename"
        try:
            validated = validate_single_component_name(raw_value, item_label=lbl)
        except FileMutationError as exc:
            raise WorkflowControlError(
                "WORKFLOW_PARAMETER_INVALID",
                exc.message,
                underlying_error_code=exc.error_code,
            ) from exc
        return validated

    if vt == WorkflowParameterType.DOCUMENT_REFERENCE:
        val = raw_value.strip()
        if not val:
            raise WorkflowControlError("WORKFLOW_PARAMETER_INVALID", f"Parameter '{param.name}' cannot be empty.")
        if ":" in val or val.startswith(("/", "\\")) or ".." in val.replace("\\", "/").split("/"):
            raise WorkflowControlError(
                "WORKFLOW_PARAMETER_INVALID",
                f"Document reference '{param.name}' must be a safe relative path without traversal or drive letters.",
            )
        return val

    if vt == WorkflowParameterType.APPROVED_ROOT_ID:
        cand = raw_value.strip().lower()
        if not cand:
            raise WorkflowControlError("WORKFLOW_PARAMETER_INVALID", f"Parameter '{param.name}' cannot be empty.")
        if ":" in cand or "/" in cand or "\\" in cand or ".." in cand:
            raise WorkflowControlError(
                "WORKFLOW_PARAMETER_INVALID",
                f"Root parameter '{param.name}' must be an approved root ID/alias, not a raw filesystem path.",
            )
        if root_registry is not None:
            try:
                roots = root_registry.resolve_requested_roots(cand)
            except Exception as exc:  # noqa: BLE001
                raise WorkflowControlError(
                    "WORKFLOW_PERMISSION_DENIED",
                    f"Root '{raw_value}' is not approved or could not be resolved.",
                    underlying_error_code=getattr(exc, "error_code", None),
                ) from exc
            if len(roots) != 1 or not roots[0].is_searchable:
                raise WorkflowControlError(
                    "WORKFLOW_PERMISSION_DENIED",
                    f"Root '{raw_value}' must resolve to a single approved root.",
                )
            return roots[0].root_id
        return cand

    raise WorkflowControlError("WORKFLOW_PARAMETER_INVALID", f"Unsupported parameter type '{vt}'.")


def validate_workflow_parameters(
    definition: WorkflowDefinition,
    raw_parameters: dict[str, Any] | None,
    *,
    root_registry: ApprovedRootRegistry | None = None,
) -> dict[str, Any]:
    """Validate complete caller parameter dictionary rejecting unknown/injected keys."""
    supplied = dict(raw_parameters or {})
    unknown = [k for k in supplied if k not in definition.parameters]
    if unknown:
        raise WorkflowControlError(
            "WORKFLOW_PARAMETER_INVALID",
            f"Unknown workflow parameter(s) for '{definition.workflow_id}': {', '.join(sorted(unknown))}.",
        )

    validated: dict[str, Any] = {}
    for pname, pspec in definition.parameters.items():
        val = supplied.get(pname)
        resolved = validate_single_parameter(pspec, val, root_registry=root_registry)
        if resolved is not None:
            validated[pname] = resolved
    return validated
