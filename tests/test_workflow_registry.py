"""Tests for Part 4.5 WorkflowRegistry registration, duplicates, aliases, and availability reporting."""

from __future__ import annotations

from pathlib import Path

import pytest

from jarvis_lite.tools.workflow_control.errors import WorkflowControlError
from jarvis_lite.tools.workflow_control.models import (
    WorkflowCategory,
    WorkflowDefinition,
    WorkflowStepDefinition,
)
from jarvis_lite.tools.workflow_control.registry import WorkflowRegistry
from tests.fixtures.workflows.fixture_builder import build_workflow_sandbox


def test_builtin_workflows_registered_and_capabilities_distinguish_missing_apps(tmp_path: Path) -> None:
    sb = build_workflow_sandbox(tmp_path, vscode_installed=False)
    reg = sb.workflow_service.registry

    ids = [d.workflow_id for d in reg.list_workflows()]
    assert set(ids) >= {
        "coding_workspace",
        "python_project_setup",
        "web_project_setup",
        "study_workspace",
        "open_selected_pdf",
    }
    assert reg.resolve_alias("python project banao") is not None
    assert reg.resolve_alias("CODING WORKSPACE") is not None

    cfg = sb.context.config_snapshot.config  # type: ignore[union-attr]
    caps_py = reg.get_capabilities("python_project_setup", config=cfg, app_registry=sb.app_service.registry)
    assert caps_py["registered"] is True
    assert caps_py["enabled"] is True
    assert caps_py["available"] is False
    assert "vscode" in caps_py["missing_applications"]

    caps_study = reg.get_capabilities("study_workspace", config=cfg, app_registry=sb.app_service.registry)
    assert caps_study["available"] is True
    assert caps_study["missing_applications"] == []


def test_duplicate_id_duplicate_alias_and_max_limit_rejected(tmp_path: Path) -> None:
    sb = build_workflow_sandbox(tmp_path)
    reg = WorkflowRegistry(tool_registry=sb.tool_registry, max_workflows=2)

    d1 = WorkflowDefinition(
        schema_version=1,
        workflow_id="wf_one",
        version=1,
        display_name="One",
        description="",
        aliases=("alias one",),
        category=WorkflowCategory.CUSTOM,
        parameters={},
        steps=(WorkflowStepDefinition(step_id="s1", display_name="S1", tool_id="files.list_roots"),),
    )
    reg.register(d1)

    with pytest.raises(WorkflowControlError) as exc_dup_id:
        reg.register(d1)
    assert exc_dup_id.value.error_code == "WORKFLOW_DEFINITION_INVALID"

    d_dup_alias = WorkflowDefinition(
        schema_version=1,
        workflow_id="wf_two",
        version=1,
        display_name="Two",
        description="",
        aliases=("ALIAS ONE",),
        category=WorkflowCategory.CUSTOM,
        parameters={},
        steps=(WorkflowStepDefinition(step_id="s1", display_name="S1", tool_id="files.list_roots"),),
    )
    with pytest.raises(WorkflowControlError) as exc_al:
        reg.register(d_dup_alias)
    assert exc_al.value.error_code == "WORKFLOW_DEFINITION_INVALID"

    d2 = WorkflowDefinition(
        schema_version=1,
        workflow_id="wf_two",
        version=1,
        display_name="Two",
        description="",
        aliases=("alias two",),
        category=WorkflowCategory.CUSTOM,
        parameters={},
        steps=(WorkflowStepDefinition(step_id="s1", display_name="S1", tool_id="files.list_roots"),),
    )
    reg.register(d2)

    d3 = WorkflowDefinition(
        schema_version=1,
        workflow_id="wf_three",
        version=1,
        display_name="Three",
        description="",
        aliases=(),
        category=WorkflowCategory.CUSTOM,
        parameters={},
        steps=(WorkflowStepDefinition(step_id="s1", display_name="S1", tool_id="files.list_roots"),),
    )
    with pytest.raises(WorkflowControlError) as exc_cap:
        reg.register(d3)
    assert exc_cap.value.error_code == "WORKFLOW_DEFINITION_INVALID"
