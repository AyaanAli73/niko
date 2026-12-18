"""Tests for typed workflow parameters, injection guards, and missing-parameter prompts."""

from __future__ import annotations

from pathlib import Path

import pytest

from jarvis_lite.tools.workflow_control.errors import WorkflowControlError
from jarvis_lite.tools.workflow_control.parameters import validate_workflow_parameters
from tests.fixtures.workflows.fixture_builder import build_workflow_sandbox


def test_parameter_validation_and_missing_prompt_clarification(tmp_path: Path) -> None:
    sb = build_workflow_sandbox(tmp_path)
    defn = sb.workflow_service.resolve_workflow("python_project_setup")

    # Missing required project_name produces structured prompt without mutating
    with pytest.raises(WorkflowControlError) as exc_miss:
        sb.workflow_service.preview(
            workflow_id="python_project_setup",
            parameters={"root": "projects"},
            context=sb.context,
        )
    assert exc_miss.value.error_code == "WORKFLOW_PARAMETER_MISSING"
    assert "project ka naam" in exc_miss.value.message.lower()

    # Valid parameters resolve clean approved root ID
    validated = validate_workflow_parameters(
        defn,
        {"root": "projects", "project_name": "My App नमस्ते"},
        root_registry=sb.file_service.search_service.root_registry,
    )
    assert validated["root"] == "projects"
    assert validated["project_name"] == "My App नमस्ते"


def test_parameter_rejects_traversal_reserved_names_code_templates_and_bad_types(tmp_path: Path) -> None:
    sb = build_workflow_sandbox(tmp_path)
    defn = sb.workflow_service.resolve_workflow("python_project_setup")
    reg = sb.file_service.search_service.root_registry

    for bad_name in ("../escape", "sub/dir", "CON", "bad:stream", "{{7*7}}", "a.", ""):
        with pytest.raises(WorkflowControlError) as exc_n:
            validate_workflow_parameters(defn, {"root": "projects", "project_name": bad_name}, root_registry=reg)
        assert exc_n.value.error_code == "WORKFLOW_PARAMETER_INVALID"

    for bad_root in ("C:\\Windows", "../outside", "unapproved_drive"):
        with pytest.raises(WorkflowControlError) as exc_r:
            validate_workflow_parameters(defn, {"root": bad_root, "project_name": "ValidApp"}, root_registry=reg)
        assert exc_r.value.error_code in {"WORKFLOW_PARAMETER_INVALID", "WORKFLOW_PERMISSION_DENIED"}

    # Wrong types / bounds on study_workspace
    study_def = sb.workflow_service.resolve_workflow("study_workspace")
    with pytest.raises(WorkflowControlError):
        validate_workflow_parameters(study_def, {"open_browser": "yes"}, root_registry=reg)
    with pytest.raises(WorkflowControlError):
        validate_workflow_parameters(study_def, {"volume_percent": True}, root_registry=reg)
    with pytest.raises(WorkflowControlError):
        validate_workflow_parameters(study_def, {"volume_percent": 95}, root_registry=reg)
    with pytest.raises(WorkflowControlError):
        validate_workflow_parameters(study_def, {"editor": "powershell"}, root_registry=reg)
    with pytest.raises(WorkflowControlError):
        validate_workflow_parameters(study_def, {"unexpected": 1}, root_registry=reg)
