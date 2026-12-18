"""Tests for strict declarative workflow schema validation, dependency & reference rules."""

from __future__ import annotations

from copy import deepcopy

import pytest

from jarvis_lite.config.schema import WorkflowsConfig
from jarvis_lite.tools.catalog import register_builtin_tools
from jarvis_lite.tools.registry import ToolRegistry
from jarvis_lite.tools.workflow_control.errors import WorkflowControlError
from jarvis_lite.tools.workflow_control.schema import (
    parse_and_validate_workflow_dict,
    parse_workflow_json_bytes,
)


def _reg() -> ToolRegistry:
    r = ToolRegistry()
    register_builtin_tools(r, finalize=True)
    return r


def _base_valid() -> dict:
    return {
        "schema_version": 1,
        "workflow_id": "sample_wf",
        "version": 1,
        "display_name": "Sample",
        "description": "Sample",
        "aliases": ["sample wf"],
        "category": "DEVELOPMENT",
        "parameters": {
            "root": {"type": "approved_root_id", "required": True},
            "folder": {"type": "safe_folder_name", "required": True},
        },
        "steps": [
            {
                "step_id": "mk",
                "display_name": "Make folder",
                "tool_id": "files.create_folder",
                "arguments": {"root": {"$param": "root"}, "name": {"$param": "folder"}},
            }
        ],
    }


def test_schema_accepts_valid_and_rejects_bad_version_unknown_keys_dups_and_oversize() -> None:
    reg = _reg()
    defn = parse_and_validate_workflow_dict(_base_valid(), tool_registry=reg)
    assert defn.workflow_id == "sample_wf"

    # Duplicate JSON key rejected
    with pytest.raises(WorkflowControlError) as exc_dup_json:
        parse_workflow_json_bytes(b'{"a": 1, "a": 2}')
    assert exc_dup_json.value.error_code == "WORKFLOW_DEFINITION_INVALID"

    # Oversized definition rejected
    with pytest.raises(WorkflowControlError) as exc_big:
        parse_workflow_json_bytes(b"{}" * 40000, max_bytes=65536)
    assert exc_big.value.error_code == "WORKFLOW_DEFINITION_INVALID"

    # Bad schema version
    bad_sv = _base_valid()
    bad_sv["schema_version"] = 99
    with pytest.raises(WorkflowControlError) as exc_sv:
        parse_and_validate_workflow_dict(bad_sv, tool_registry=reg)
    assert exc_sv.value.error_code == "WORKFLOW_SCHEMA_UNSUPPORTED"

    # Unknown top key & forbidden override key
    bad_unk = _base_valid()
    bad_unk["extra_field"] = True
    with pytest.raises(WorkflowControlError):
        parse_and_validate_workflow_dict(bad_unk, tool_registry=reg)

    bad_forb = _base_valid()
    bad_forb["bypass_permissions"] = True
    with pytest.raises(WorkflowControlError):
        parse_and_validate_workflow_dict(bad_forb, tool_registry=reg)


def test_schema_rejects_duplicate_step_unknown_nested_tool_code_and_step_limit() -> None:
    reg = _reg()

    # Duplicate step_id
    dup_st = _base_valid()
    dup_st["steps"].append(deepcopy(dup_st["steps"][0]))
    with pytest.raises(WorkflowControlError):
        parse_and_validate_workflow_dict(dup_st, tool_registry=reg)

    # Unknown tool
    unk_t = _base_valid()
    unk_t["steps"][0]["tool_id"] = "shell.exec"
    with pytest.raises(WorkflowControlError) as exc_u:
        parse_and_validate_workflow_dict(unk_t, tool_registry=reg)
    assert exc_u.value.error_code == "WORKFLOW_TOOL_UNAVAILABLE"

    # Nested workflows.* rejected strictly
    nest = _base_valid()
    nest["steps"][0] = {"step_id": "s1", "tool_id": "workflows.run", "arguments": {"workflow_id": "coding_workspace"}}
    with pytest.raises(WorkflowControlError) as exc_nest:
        parse_and_validate_workflow_dict(nest, tool_registry=reg)
    assert exc_nest.value.error_code == "WORKFLOW_DEFINITION_INVALID"

    # Code-like literal rejected
    code_lit = _base_valid()
    code_lit["steps"][0]["arguments"]["name"] = "eval('1+1')"
    with pytest.raises(WorkflowControlError):
        parse_and_validate_workflow_dict(code_lit, tool_registry=reg)

    # Excessive step count rejected
    many = _base_valid()
    many["steps"] = [
        {"step_id": f"s{i}", "tool_id": "files.list_roots", "arguments": {}} for i in range(12)
    ]
    with pytest.raises(WorkflowControlError):
        parse_and_validate_workflow_dict(many, tool_registry=reg, workflows_config=WorkflowsConfig(max_steps=10))
