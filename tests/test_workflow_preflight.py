"""Tests for whole-workflow preflight, symbolic future paths, missing apps/permissions, and collisions."""

from __future__ import annotations

from pathlib import Path

from jarvis_lite.tools.workflow_control.models import WorkflowStatus
from tests.fixtures.workflows.fixture_builder import build_workflow_sandbox


def test_preflight_blocks_before_mutation_when_vscode_missing_or_source_disabled(tmp_path: Path) -> None:
    # Missing VS Code -> preflight blocks BEFORE Step 1 creates any folder!
    sb_no_vscode = build_workflow_sandbox(tmp_path / "no_vsc", vscode_installed=False)
    rec = sb_no_vscode.workflow_service.run(
        workflow_id="python_project_setup",
        parameters={"root": "projects", "project_name": "ShouldNotExist"},
        tool_executor=sb_no_vscode.tool_executor,
        context=sb_no_vscode.context,
    )
    assert rec.status == WorkflowStatus.FAILED
    assert rec.error_code == "NOT_INSTALLED"
    assert not (sb_no_vscode.approved_projects_dir / "ShouldNotExist").exists()

    # Source file creation disabled -> blocks BEFORE folder creation!
    sb_no_src = build_workflow_sandbox(tmp_path / "no_src", vscode_installed=True, source_creation_enabled=False)
    rec_src = sb_no_src.workflow_service.run(
        workflow_id="python_project_setup",
        parameters={"root": "projects", "project_name": "BlockedSrc"},
        tool_executor=sb_no_src.tool_executor,
        context=sb_no_src.context,
    )
    assert rec_src.status == WorkflowStatus.FAILED
    assert rec_src.error_code == "UNSUPPORTED_FILE_EXTENSION"
    assert not (sb_no_src.approved_projects_dir / "BlockedSrc").exists()


def test_preflight_blocks_readonly_root_and_existing_project_collision_cleanly(tmp_path: Path) -> None:
    sb = build_workflow_sandbox(tmp_path)

    # Read-only root lacks create_folder & create_file
    prev_ro = sb.workflow_service.preview(
        workflow_id="python_project_setup",
        parameters={"root": "readonly", "project_name": "DemoRO"},
        context=sb.context,
    )
    assert prev_ro["preflight"]["passed"] is False
    assert "files.roots.readonly.allow_create_folder" in prev_ro["preflight"]["missing_permissions"]

    # Existing project collision leaves existing ExistingProject/main.py completely untouched
    prev_dup = sb.workflow_service.preview(
        workflow_id="python_project_setup",
        parameters={"root": "projects", "project_name": "ExistingProject"},
        context=sb.context,
    )
    assert prev_dup["preflight"]["passed"] is False
    assert "projects/ExistingProject" in prev_dup["preflight"]["collisions_detected"]
    assert (sb.approved_projects_dir / "ExistingProject" / "main.py").read_bytes() == sb.existing_project_main_bytes


def test_preflight_validates_symbolic_future_paths_and_issues_confirmation_without_mkdir(tmp_path: Path) -> None:
    sb = build_workflow_sandbox(tmp_path)
    prev = sb.workflow_service.preview(
        workflow_id="web_project_setup",
        parameters={"root": "projects", "project_name": "NewWebSite"},
        context=sb.context,
    )
    pf = prev["preflight"]
    assert pf["passed"] is True
    assert "projects/NewWebSite/" in pf["symbolic_future_paths"]
    assert "projects/NewWebSite/index.html" in pf["symbolic_future_paths"]
    assert prev["confirmation_required"] is True
    assert prev["confirmation_reference"]
    assert not (sb.approved_projects_dir / "NewWebSite").exists()
