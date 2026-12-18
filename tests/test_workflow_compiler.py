"""Tests for WorkflowCompiler dependencies, output bindings, plan hashing, and staleness detection."""

from __future__ import annotations

import copy
from pathlib import Path

import pytest

from jarvis_lite.tools.workflow_control.errors import WorkflowControlError
from jarvis_lite.tools.workflow_control.schema import parse_and_validate_workflow_dict
from tests.fixtures.workflows.fixture_builder import build_workflow_sandbox


def test_dependency_cycle_forward_ref_and_invalid_output_binding_rejected(tmp_path: Path) -> None:
    sb = build_workflow_sandbox(tmp_path)
    reg = sb.tool_registry

    # Self-dependency
    with pytest.raises(WorkflowControlError) as exc_self:
        parse_and_validate_workflow_dict(
            {
                "schema_version": 1,
                "workflow_id": "bad_self",
                "display_name": "Bad",
                "steps": [{"step_id": "s1", "tool_id": "files.list_roots", "depends_on": ["s1"]}],
            },
            tool_registry=reg,
        )
    assert exc_self.value.error_code == "WORKFLOW_DEPENDENCY_CYCLE"

    # Forward dependency
    with pytest.raises(WorkflowControlError) as exc_fwd:
        parse_and_validate_workflow_dict(
            {
                "schema_version": 1,
                "workflow_id": "bad_fwd",
                "display_name": "Bad",
                "steps": [
                    {"step_id": "s1", "tool_id": "files.list_roots", "depends_on": ["s2"]},
                    {"step_id": "s2", "tool_id": "files.list_roots"},
                ],
            },
            tool_registry=reg,
        )
    assert exc_fwd.value.error_code == "WORKFLOW_DEPENDENCY_INVALID"

    # Unknown output field & incompatible output type
    with pytest.raises(WorkflowControlError) as exc_out_fld:
        parse_and_validate_workflow_dict(
            {
                "schema_version": 1,
                "workflow_id": "bad_out1",
                "display_name": "Bad",
                "parameters": {"root": {"type": "approved_root_id", "required": True}},
                "steps": [
                    {"step_id": "s1", "tool_id": "files.create_folder", "arguments": {"root": {"$param": "root"}, "name": "Demo"}},
                    {
                        "step_id": "s2",
                        "tool_id": "files.create_file",
                        "depends_on": ["s1"],
                        "arguments": {
                            "root": {"$param": "root"},
                            "relative_parent": {"$output": {"step": "s1", "field": "nonexistent_field"}},
                            "name": "a.txt",
                        },
                    },
                ],
            },
            tool_registry=reg,
        )
    assert exc_out_fld.value.error_code == "WORKFLOW_OUTPUT_REFERENCE_INVALID"

    # Type mismatch: integer output into string argument
    with pytest.raises(WorkflowControlError) as exc_out_type:
        parse_and_validate_workflow_dict(
            {
                "schema_version": 1,
                "workflow_id": "bad_out2",
                "display_name": "Bad",
                "parameters": {"root": {"type": "approved_root_id", "required": True}},
                "steps": [
                    {"step_id": "s1", "tool_id": "files.find", "arguments": {"root": {"$param": "root"}}},
                    {
                        "step_id": "s2",
                        "tool_id": "documents.open",
                        "depends_on": ["s1"],
                        "arguments": {
                            "snapshot_id": {"$output": {"step": "s1", "field": "returned_count"}},
                            "index": 1,
                        },
                    },
                ],
            },
            tool_registry=reg,
        )
    assert exc_out_type.value.error_code == "WORKFLOW_OUTPUT_REFERENCE_INVALID"


def test_stable_plan_hash_stale_parameter_changed_definition_and_expired_plan(tmp_path: Path) -> None:
    now = [100.0]
    sb = build_workflow_sandbox(tmp_path)
    sb.workflow_service.engine._clock = lambda: now[0]
    sb.workflow_service.engine._compiler._clock = lambda: now[0]

    prev1 = sb.workflow_service.preview(
        workflow_id="python_project_setup",
        parameters={"root": "projects", "project_name": "DemoA"},
        context=sb.context,
    )
    prev2 = sb.workflow_service.preview(
        workflow_id="python_project_setup",
        parameters={"root": "projects", "project_name": "DemoA"},
        context=sb.context,
    )
    assert prev1["plan"]["plan_hash"] == prev2["plan"]["plan_hash"]
    assert prev1["plan"]["unresolved_output_bindings"]  # preserved cleanly without execution
    assert not (sb.approved_projects_dir / "DemoA").exists()

    # Parameter change invalidates plan_id
    with pytest.raises(WorkflowControlError) as exc_stale_p:
        sb.workflow_service.run(
            workflow_id="python_project_setup",
            parameters={"root": "projects", "project_name": "DemoB"},
            tool_executor=sb.tool_executor,
            context=sb.context,
            plan_id=prev1["plan"]["plan_id"],
            confirmation_reference=prev1["confirmation_reference"],
        )
    assert exc_stale_p.value.error_code == "WORKFLOW_PLAN_STALE"

    # Definition change invalidates plan_id cleanly
    orig_def = sb.workflow_service.resolve_workflow("python_project_setup")
    altered_def = copy.deepcopy(orig_def)
    object.__setattr__(altered_def, "definition_hash", "modified_hash_999")
    with pytest.raises(WorkflowControlError) as exc_stale_d:
        sb.workflow_service.engine.run(
            altered_def,
            {"root": "projects", "project_name": "DemoA"},
            tool_executor=sb.tool_executor,
            context=sb.context,
            plan_id=prev1["plan"]["plan_id"],
        )
    assert exc_stale_d.value.error_code == "WORKFLOW_PLAN_STALE"

    # Expired plan rejected cleanly
    now[0] += 1000.0
    with pytest.raises(WorkflowControlError) as exc_exp:
        sb.workflow_service.run(
            workflow_id="python_project_setup",
            parameters={"root": "projects", "project_name": "DemoA"},
            tool_executor=sb.tool_executor,
            context=sb.context,
            plan_id=prev2["plan"]["plan_id"],
        )
    assert exc_exp.value.error_code == "WORKFLOW_PLAN_STALE"
