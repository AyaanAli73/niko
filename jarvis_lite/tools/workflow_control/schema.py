"""Strict declarative workflow JSON parsing, dependency validation, and security linting."""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any

from jarvis_lite.config.schema import WorkflowsConfig
from jarvis_lite.tools.registry import ToolRegistry
from jarvis_lite.tools.workflow_control.errors import WorkflowControlError
from jarvis_lite.tools.workflow_control.models import (
    WorkflowCategory,
    WorkflowDefinition,
    WorkflowFailurePolicy,
    WorkflowParameter,
    WorkflowParameterType,
    WorkflowStepDefinition,
)
from jarvis_lite.tools.workflow_control.references import (
    ALLOWED_STEP_OUTPUT_FIELDS,
    inspect_reference_value,
)

WORKFLOW_SCHEMA_VERSION = 1

_ID_RE = re.compile(r"^[a-z][a-z0-9_]{1,63}$")
_CODE_EXPR_RE = re.compile(r"(?:\b__import__\s*\(|\beval\s*\(|\bexec\s*\(|\bos\.system\s*\(|\bsubprocess\.)", re.IGNORECASE)

_FORBIDDEN_OVERRIDE_KEYS = frozenset(
    {
        "bypass_permissions",
        "force_execution",
        "allow_all_tools",
        "approve_everything",
        "skip_preflight",
        "ignore_collisions",
        "script",
        "command",
        "shell_command",
        "python_code",
    }
)

_ALLOWED_TOP_KEYS = frozenset(
    {
        "schema_version",
        "workflow_id",
        "version",
        "display_name",
        "description",
        "aliases",
        "category",
        "parameters",
        "steps",
        "risk_level",
        "default_timeout_seconds",
        "confirmation_policy",
        "failure_policy",
        "enabled",
        "introduced_in_phase",
    }
)

_ALLOWED_PARAM_KEYS = frozenset(
    {
        "type",
        "required",
        "default",
        "description",
        "minimum",
        "maximum",
        "allowed_values",
        "max_length",
        "validator_id",
        "prompt_text",
    }
)

_ALLOWED_STEP_KEYS = frozenset(
    {
        "step_id",
        "display_name",
        "tool_id",
        "arguments",
        "depends_on",
        "when",
        "required",
        "timeout_seconds",
        "accepted_outcomes",
        "verification_required",
        "failure_policy",
        "output_bindings",
        "requires_app",
        "requires_source_extensions",
    }
)

_TYPE_COMPATIBILITY: dict[str, set[str]] = {
    "string": {"string", "enum", "approved_root_id", "safe_filename", "safe_folder_name", "document_reference"},
    "integer": {"integer"},
    "number": {"integer"},
    "boolean": {"boolean"},
}


def _no_duplicate_keys_hook(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in pairs:
        if k in out:
            raise WorkflowControlError("WORKFLOW_DEFINITION_INVALID", f"Duplicate JSON key '{k}' detected.")
        out[k] = v
    return out


def parse_workflow_json_bytes(raw_bytes: bytes, *, max_bytes: int = 65_536) -> dict[str, Any]:
    """Strictly parse bounded UTF-8 JSON rejecting duplicate keys and invalid JSON."""
    if len(raw_bytes) > max_bytes:
        raise WorkflowControlError(
            "WORKFLOW_DEFINITION_INVALID",
            f"Workflow definition exceeds max_definition_bytes ({len(raw_bytes)} > {max_bytes}).",
        )
    try:
        text = raw_bytes.decode("utf-8", errors="strict")
    except UnicodeDecodeError as exc:
        raise WorkflowControlError("WORKFLOW_DEFINITION_INVALID", "Workflow definition must be strict UTF-8.") from exc
    try:
        parsed = json.loads(text, object_pairs_hook=_no_duplicate_keys_hook)
    except WorkflowControlError:
        raise
    except json.JSONDecodeError as exc:
        raise WorkflowControlError("WORKFLOW_DEFINITION_INVALID", f"Invalid JSON in workflow definition: {exc.msg}") from exc
    if not isinstance(parsed, dict):
        raise WorkflowControlError("WORKFLOW_DEFINITION_INVALID", "Workflow definition root must be a JSON object.")
    return parsed


def _canonical_def_hash(raw_dict: dict[str, Any]) -> str:
    payload = json.dumps(raw_dict, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def parse_and_validate_workflow_dict(
    raw: dict[str, Any],
    *,
    source: str = "builtin",
    tool_registry: ToolRegistry | None = None,
    workflows_config: WorkflowsConfig | None = None,
) -> WorkflowDefinition:
    """Validate workflow dictionary schema, dependencies, output bindings, and security constraints."""
    if not isinstance(raw, dict):
        raise WorkflowControlError("WORKFLOW_DEFINITION_INVALID", "Workflow definition must be a dictionary.")

    bad_forbidden = [k for k in raw if k in _FORBIDDEN_OVERRIDE_KEYS]
    if bad_forbidden:
        raise WorkflowControlError(
            "WORKFLOW_DEFINITION_INVALID",
            f"Forbidden security-override or script field(s) present: {', '.join(sorted(bad_forbidden))}.",
        )

    unknown_top = set(raw.keys()) - _ALLOWED_TOP_KEYS
    if unknown_top:
        raise WorkflowControlError(
            "WORKFLOW_DEFINITION_INVALID",
            f"Unknown workflow field(s): {', '.join(sorted(unknown_top))}.",
        )

    sv = raw.get("schema_version")
    if isinstance(sv, bool) or sv != WORKFLOW_SCHEMA_VERSION:
        raise WorkflowControlError(
            "WORKFLOW_SCHEMA_UNSUPPORTED",
            f"Unsupported workflow schema_version '{sv}'; expected {WORKFLOW_SCHEMA_VERSION}.",
        )

    wf_id = raw.get("workflow_id")
    if not isinstance(wf_id, str) or not _ID_RE.match(wf_id):
        raise WorkflowControlError("WORKFLOW_DEFINITION_INVALID", f"Invalid workflow_id '{wf_id}'.")

    ver = raw.get("version", 1)
    if isinstance(ver, bool) or not isinstance(ver, int) or ver < 1:
        raise WorkflowControlError("WORKFLOW_DEFINITION_INVALID", "Workflow 'version' must be a positive integer.")

    disp = raw.get("display_name")
    desc = raw.get("description", "")
    if not isinstance(disp, str) or not disp.strip() or not isinstance(desc, str):
        raise WorkflowControlError("WORKFLOW_DEFINITION_INVALID", "Workflow display_name and description must be strings.")

    aliases_raw = raw.get("aliases", [])
    if not isinstance(aliases_raw, list) or not all(isinstance(a, str) and a.strip() for a in aliases_raw):
        raise WorkflowControlError("WORKFLOW_DEFINITION_INVALID", "Workflow aliases must be a list of non-empty strings.")
    aliases = tuple(dict.fromkeys(a.strip().lower() for a in aliases_raw))

    try:
        category = WorkflowCategory(str(raw.get("category", "DEVELOPMENT")).upper())
    except ValueError as exc:
        raise WorkflowControlError("WORKFLOW_DEFINITION_INVALID", f"Invalid workflow category '{raw.get('category')}'.") from exc

    try:
        wf_fail_pol = WorkflowFailurePolicy(str(raw.get("failure_policy", "STOP")).upper())
    except ValueError as exc:
        raise WorkflowControlError("WORKFLOW_DEFINITION_INVALID", f"Invalid failure_policy '{raw.get('failure_policy')}'.") from exc

    risk_level = str(raw.get("risk_level", "REVERSIBLE")).upper()
    if risk_level not in {"READ_ONLY", "REVERSIBLE", "CONTEXT_SENSITIVE", "DISRUPTIVE"}:
        raise WorkflowControlError("WORKFLOW_DEFINITION_INVALID", f"Invalid workflow risk_level '{risk_level}'.")

    max_wf_timeout = workflows_config.max_timeout_seconds if workflows_config else 120
    wf_timeout = raw.get("default_timeout_seconds", 60)
    if isinstance(wf_timeout, bool) or not isinstance(wf_timeout, int) or not (1 <= wf_timeout <= max_wf_timeout):
        raise WorkflowControlError(
            "WORKFLOW_DEFINITION_INVALID",
            f"default_timeout_seconds must be an integer between 1 and {max_wf_timeout}.",
        )

    conf_pol = raw.get("confirmation_policy") or {"required_for_mutations": True, "always_required": False}
    if not isinstance(conf_pol, dict) or not set(conf_pol.keys()).issubset({"required_for_mutations", "always_required"}):
        raise WorkflowControlError("WORKFLOW_DEFINITION_INVALID", "Invalid confirmation_policy keys.")

    # Parameters validation
    params_raw = raw.get("parameters", {})
    if not isinstance(params_raw, dict):
        raise WorkflowControlError("WORKFLOW_DEFINITION_INVALID", "'parameters' must be an object.")
    params: dict[str, WorkflowParameter] = {}
    for pname, pspec in params_raw.items():
        if not isinstance(pname, str) or not _ID_RE.match(pname) or not isinstance(pspec, dict):
            raise WorkflowControlError("WORKFLOW_DEFINITION_INVALID", f"Invalid parameter definition '{pname}'.")
        if any(k in _FORBIDDEN_OVERRIDE_KEYS for k in pspec):
            raise WorkflowControlError("WORKFLOW_DEFINITION_INVALID", f"Forbidden key in parameter '{pname}'.")
        unk_p = set(pspec.keys()) - _ALLOWED_PARAM_KEYS
        if unk_p:
            raise WorkflowControlError("WORKFLOW_DEFINITION_INVALID", f"Unknown parameter field(s) on '{pname}': {sorted(unk_p)}.")
        try:
            ptype = WorkflowParameterType(str(pspec.get("type", "")).lower())
        except ValueError as exc:
            raise WorkflowControlError("WORKFLOW_DEFINITION_INVALID", f"Unsupported parameter type '{pspec.get('type')}' on '{pname}'.") from exc

        allowed_vals = pspec.get("allowed_values") or []
        if not isinstance(allowed_vals, list):
            raise WorkflowControlError("WORKFLOW_DEFINITION_INVALID", f"allowed_values on '{pname}' must be a list.")
        params[pname] = WorkflowParameter(
            name=pname,
            value_type=ptype,
            required=bool(pspec.get("required", False)),
            default=pspec.get("default"),
            description=str(pspec.get("description", "")),
            minimum=pspec.get("minimum"),
            maximum=pspec.get("maximum"),
            allowed_values=tuple(allowed_vals),
            max_length=pspec.get("max_length"),
            validator_id=pspec.get("validator_id"),
            prompt_text=pspec.get("prompt_text"),
        )

    # Steps validation
    steps_raw = raw.get("steps")
    if not isinstance(steps_raw, list) or not steps_raw:
        raise WorkflowControlError("WORKFLOW_DEFINITION_INVALID", "Workflow must declare a non-empty list of steps.")

    max_steps = workflows_config.max_steps if workflows_config else 10
    hard_max = workflows_config.hard_max_steps if workflows_config else 20
    if len(steps_raw) > min(max_steps, hard_max):
        raise WorkflowControlError(
            "WORKFLOW_DEFINITION_INVALID",
            f"Workflow declares {len(steps_raw)} steps, exceeding configured max_steps={min(max_steps, hard_max)}.",
        )

    seen_step_ids: set[str] = set()
    step_order_map: dict[str, int] = {}
    step_tool_map: dict[str, str] = {}
    parsed_steps: list[WorkflowStepDefinition] = []

    for idx, st_raw in enumerate(steps_raw):
        if not isinstance(st_raw, dict):
            raise WorkflowControlError("WORKFLOW_DEFINITION_INVALID", f"Step #{idx + 1} must be an object.")
        if any(k in _FORBIDDEN_OVERRIDE_KEYS for k in st_raw):
            raise WorkflowControlError("WORKFLOW_DEFINITION_INVALID", f"Forbidden key inside step #{idx + 1}.")
        unk_s = set(st_raw.keys()) - _ALLOWED_STEP_KEYS
        if unk_s:
            raise WorkflowControlError("WORKFLOW_DEFINITION_INVALID", f"Unknown step key(s): {sorted(unk_s)}.")

        sid = st_raw.get("step_id")
        if not isinstance(sid, str) or not _ID_RE.match(sid):
            raise WorkflowControlError("WORKFLOW_DEFINITION_INVALID", f"Invalid step_id '{sid}'.")
        if sid in seen_step_ids:
            raise WorkflowControlError("WORKFLOW_DEFINITION_INVALID", f"Duplicate step_id '{sid}' in workflow '{wf_id}'.")

        tool_id = st_raw.get("tool_id")
        if not isinstance(tool_id, str) or not tool_id.strip():
            raise WorkflowControlError("WORKFLOW_DEFINITION_INVALID", f"Missing tool_id in step '{sid}'.")
        tool_id = tool_id.strip()

        # Prevent recursive workflow nesting strictly
        if tool_id.startswith("workflows.") or tool_id == "automation.stop":
            raise WorkflowControlError(
                "WORKFLOW_DEFINITION_INVALID",
                f"Step '{sid}' cannot execute disallowed tool '{tool_id}' (nested workflows forbidden).",
            )

        t_defn = tool_registry.get(tool_id) if tool_registry is not None else None
        if tool_registry is not None and t_defn is None:
            raise WorkflowControlError(
                "WORKFLOW_TOOL_UNAVAILABLE",
                f"Step '{sid}' references unregistered tool '{tool_id}'.",
            )

        args_raw = st_raw.get("arguments", {})
        if not isinstance(args_raw, dict):
            raise WorkflowControlError("WORKFLOW_DEFINITION_INVALID", f"Arguments in step '{sid}' must be an object.")

        deps_raw = st_raw.get("depends_on", [])
        if not isinstance(deps_raw, list) or not all(isinstance(d, str) for d in deps_raw):
            raise WorkflowControlError("WORKFLOW_DEFINITION_INVALID", f"depends_on in step '{sid}' must be string step IDs.")

        # Validate dependency existence & sequential ordering (no self, missing, or forward deps / cycles)
        for dep in deps_raw:
            if dep == sid:
                raise WorkflowControlError("WORKFLOW_DEPENDENCY_CYCLE", f"Step '{sid}' cannot depend on itself.")
            if dep not in step_order_map:
                # Could be forward or missing
                later_ids = {str(x.get("step_id")) for x in steps_raw[idx + 1 :] if isinstance(x, dict)}
                if dep in later_ids:
                    raise WorkflowControlError(
                        "WORKFLOW_DEPENDENCY_INVALID",
                        f"Forward or cyclic dependency detected: '{sid}' depends on later step '{dep}'.",
                    )
                raise WorkflowControlError(
                    "WORKFLOW_DEPENDENCY_INVALID",
                    f"Step '{sid}' depends on unknown step '{dep}'.",
                )

        # Validate conditional predicate structure
        when_raw = st_raw.get("when")
        if when_raw is not None:
            if not isinstance(when_raw, dict) or not (
                set(when_raw.keys()) == {"param_present"} or set(when_raw.keys()) == {"param", "equals"}
            ):
                raise WorkflowControlError("WORKFLOW_DEFINITION_INVALID", f"Invalid 'when' predicate in step '{sid}'.")
            ref_p = when_raw.get("param_present") or when_raw.get("param")
            if ref_p not in params:
                raise WorkflowControlError("WORKFLOW_DEFINITION_INVALID", f"Predicate references unknown parameter '{ref_p}'.")

        # Validate arguments + references against declared params, prior steps, and ToolRegistry schema
        t_props = t_defn.input_schema.property_map() if t_defn is not None else None
        for arg_k, arg_v in args_raw.items():
            if t_props is not None and arg_k not in t_props:
                raise WorkflowControlError(
                    "WORKFLOW_DEFINITION_INVALID",
                    f"Step '{sid}' passes unknown argument '{arg_k}' to tool '{tool_id}'.",
                )
            kind, detail = inspect_reference_value(arg_v)
            if kind == "literal" and isinstance(arg_v, str) and _CODE_EXPR_RE.search(arg_v):
                raise WorkflowControlError("WORKFLOW_DEFINITION_INVALID", f"Code-like expression rejected in '{sid}.{arg_k}'.")
            elif kind == "param":
                if detail not in params:
                    raise WorkflowControlError(
                        "WORKFLOW_DEFINITION_INVALID",
                        f"Step '{sid}' references undeclared parameter '{detail}'.",
                    )
                if t_props is not None:
                    expected_t = t_props[arg_k].field_type
                    p_vt = params[detail].value_type.value
                    if expected_t in _TYPE_COMPATIBILITY and p_vt not in _TYPE_COMPATIBILITY[expected_t]:
                        raise WorkflowControlError(
                            "WORKFLOW_DEFINITION_INVALID",
                            f"Parameter '{detail}' ({p_vt}) is incompatible with '{tool_id}.{arg_k}' ({expected_t}).",
                        )
            elif kind == "output":
                prod_step, prod_field = detail
                if prod_step == sid or prod_step not in step_order_map:
                    raise WorkflowControlError(
                        "WORKFLOW_OUTPUT_REFERENCE_INVALID",
                        f"Step '{sid}' references non-preceding or unknown output '{prod_step}.{prod_field}'.",
                    )
                prod_tool = step_tool_map[prod_step]
                allowed_out = ALLOWED_STEP_OUTPUT_FIELDS.get(prod_tool, {})
                if prod_field not in allowed_out:
                    raise WorkflowControlError(
                        "WORKFLOW_OUTPUT_REFERENCE_INVALID",
                        f"Field '{prod_field}' is not a permitted verified output of tool '{prod_tool}'.",
                    )
                if t_props is not None:
                    out_t = allowed_out[prod_field]
                    expected_t = t_props[arg_k].field_type
                    if out_t != expected_t:
                        raise WorkflowControlError(
                            "WORKFLOW_OUTPUT_REFERENCE_INVALID",
                            f"Output '{prod_step}.{prod_field}' ({out_t}) does not match '{tool_id}.{arg_k}' ({expected_t}).",
                        )

        try:
            st_fail = WorkflowFailurePolicy(str(st_raw.get("failure_policy", wf_fail_pol.value)).upper())
        except ValueError as exc:
            raise WorkflowControlError("WORKFLOW_DEFINITION_INVALID", f"Invalid step failure_policy in '{sid}'.") from exc

        acc_out = tuple(str(x).upper() for x in (st_raw.get("accepted_outcomes") or ["VERIFIED"]))
        out_bind = tuple(str(x) for x in (st_raw.get("output_bindings") or []))
        allowed_prod = ALLOWED_STEP_OUTPUT_FIELDS.get(tool_id, {})
        for ob in out_bind:
            if ob not in allowed_prod:
                raise WorkflowControlError(
                    "WORKFLOW_OUTPUT_REFERENCE_INVALID",
                    f"Step '{sid}' declares unsupported output binding '{ob}' for tool '{tool_id}'.",
                )

        t_step = float(st_raw.get("timeout_seconds", workflows_config.default_step_timeout_seconds if workflows_config else 10.0))
        if t_step <= 0 or t_step > 60.0:
            raise WorkflowControlError("WORKFLOW_DEFINITION_INVALID", f"Step '{sid}' timeout_seconds out of bounds (1..60s).")

        seen_step_ids.add(sid)
        step_order_map[sid] = idx
        step_tool_map[sid] = tool_id
        parsed_steps.append(
            WorkflowStepDefinition(
                step_id=sid,
                display_name=str(st_raw.get("display_name") or sid),
                tool_id=tool_id,
                arguments=dict(args_raw),
                depends_on=tuple(deps_raw),
                when=dict(when_raw) if when_raw else None,
                required=bool(st_raw.get("required", True)),
                timeout_seconds=t_step,
                accepted_outcomes=acc_out,
                verification_required=bool(st_raw.get("verification_required", True)),
                failure_policy=st_fail,
                output_bindings=out_bind,
                requires_app=str(st_raw["requires_app"]) if st_raw.get("requires_app") else None,
                requires_source_extensions=bool(st_raw.get("requires_source_extensions", False)),
            )
        )

    return WorkflowDefinition(
        schema_version=sv,
        workflow_id=wf_id,
        version=ver,
        display_name=disp.strip(),
        description=desc.strip(),
        aliases=aliases,
        category=category,
        parameters=params,
        steps=tuple(parsed_steps),
        risk_level=risk_level,
        default_timeout_seconds=wf_timeout,
        confirmation_policy=dict(conf_pol),
        failure_policy=wf_fail_pol,
        enabled=bool(raw.get("enabled", True)),
        source=source,
        definition_hash=_canonical_def_hash(raw),
        introduced_in_phase=str(raw.get("introduced_in_phase", "Phase 04 (Part 4.5)")),
    )
