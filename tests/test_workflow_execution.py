"""Tests for sequential workflow execution, confirmation binding, partial completion, and pause/resume."""

from __future__ import annotations

from pathlib import Path

from jarvis_lite.tools.workflow_control.models import StepStatus, WorkflowStatus
from jarvis_lite.tools.workflow_control.schema import parse_and_validate_workflow_dict
from tests.fixtures.workflows.fixture_builder import build_workflow_sandbox


def test_python_and_web_project_workflows_execute_cleanly_end_to_end(tmp_path: Path) -> None:
    sb = build_workflow_sandbox(tmp_path, verify_document_open_in_sandbox=True)

    # Without confirmation, run pauses cleanly in AWAITING_CONFIRMATION without mutating
    await_rec = sb.workflow_service.run(
        workflow_id="python_project_setup",
        parameters={"root": "projects", "project_name": "AlphaPy"},
        tool_executor=sb.tool_executor,
        context=sb.context,
    )
    assert await_rec.status == WorkflowStatus.AWAITING_CONFIRMATION
    assert await_rec.confirmation_reference
    assert not (sb.approved_projects_dir / "AlphaPy").exists()

    # Resume cleanly with bound confirmation token
    done_rec = sb.workflow_service.resume(
        run_id=await_rec.run_id,
        tool_executor=sb.tool_executor,
        context=sb.context,
        confirmation_reference=await_rec.confirmation_reference,
    )
    assert done_rec.status == WorkflowStatus.COMPLETED
    assert done_rec.verified_steps == 5
    main_py = sb.approved_projects_dir / "AlphaPy" / "main.py"
    assert main_py.is_file()
    assert 'print("Hello from JARVIS Lite!")' in main_py.read_text(encoding="utf-8")
    assert sb.app_service.launched == ["vscode"]
    assert any("main.py" in entry for entry in sb.opened_documents)

    # Web project setup creates index.html, style.css, script.js cleanly without parameter injection into HTML
    prev_web = sb.workflow_service.preview(
        workflow_id="web_project_setup",
        parameters={"root": "projects", "project_name": "PortfolioSite"},
        context=sb.context,
    )
    web_rec = sb.workflow_service.run(
        workflow_id="web_project_setup",
        parameters={"root": "projects", "project_name": "PortfolioSite"},
        tool_executor=sb.tool_executor,
        context=sb.context,
        confirmation_reference=prev_web["confirmation_reference"],
    )
    assert web_rec.status == WorkflowStatus.COMPLETED
    web_dir = sb.approved_projects_dir / "PortfolioSite"
    assert (web_dir / "index.html").is_file()
    assert (web_dir / "style.css").is_file()
    assert (web_dir / "script.js").is_file()
    assert "PortfolioSite" not in (web_dir / "index.html").read_text(encoding="utf-8")


def test_partial_completion_preserves_created_files_when_vscode_launch_fails(tmp_path: Path) -> None:
    sb = build_workflow_sandbox(tmp_path, fail_app_aliases={"vscode"})
    prev = sb.workflow_service.preview(
        workflow_id="python_project_setup",
        parameters={"root": "projects", "project_name": "PartialDemo"},
        context=sb.context,
    )
    rec = sb.workflow_service.run(
        workflow_id="python_project_setup",
        parameters={"root": "projects", "project_name": "PartialDemo"},
        tool_executor=sb.tool_executor,
        context=sb.context,
        confirmation_reference=prev["confirmation_reference"],
    )
    assert rec.status == WorkflowStatus.PARTIALLY_COMPLETED
    assert rec.verified_steps == 3
    assert rec.failed_steps == 1
    assert rec.skipped_steps == 1
    assert rec.automatic_rollback_performed is False
    # Files created before failure remain intact!
    assert (sb.approved_projects_dir / "PartialDemo" / "main.py").is_file()
    step_map = {s.step_id: s.status for s in rec.step_receipts}
    assert step_map["create_folder"] == StepStatus.VERIFIED
    assert step_map["create_source"] == StepStatus.VERIFIED
    assert step_map["initialize_source"] == StepStatus.VERIFIED
    assert step_map["launch_editor"] == StepStatus.FAILED
    assert step_map["open_source"] == StepStatus.SKIPPED


def test_optional_step_failure_continues_under_continue_optional_only_and_step_pause_resumes(tmp_path: Path) -> None:
    sb = build_workflow_sandbox(tmp_path, fail_app_aliases={"chrome"})
    # coding_workspace opens vscode (succeeds) and optional chrome (fails) -> COMPLETED_WITH_WARNINGS
    rec_cw = sb.workflow_service.run(
        workflow_id="coding_workspace",
        parameters={"open_browser": True, "browser": "chrome"},
        tool_executor=sb.tool_executor,
        context=sb.context,
    )
    assert rec_cw.status in {WorkflowStatus.COMPLETED_WITH_WARNINGS, WorkflowStatus.PARTIALLY_COMPLETED}
    assert "vscode" in sb.app_service.launched

    # Step-level confirmation pause/resume for a reviewed rename step
    rename_wf = parse_and_validate_workflow_dict(
        {
            "schema_version": 1,
            "workflow_id": "safe_note_rename",
            "version": 1,
            "display_name": "Safe Note Rename",
            "parameters": {},
            "confirmation_policy": {"required_for_mutations": False, "always_required": False},
            "steps": [
                {
                    "step_id": "rename_notes",
                    "display_name": "Rename notes.txt",
                    "tool_id": "files.rename_file",
                    "arguments": {
                        "root": "documents",
                        "source_relative_path": "notes.txt",
                        "new_name": "notes_v2.txt",
                    },
                    "verification_required": True,
                }
            ],
        },
        tool_registry=sb.tool_registry,
    )
    sb.workflow_service.registry.register(rename_wf)
    await_wf = sb.workflow_service.run(
        workflow_id="safe_note_rename",
        parameters={},
        tool_executor=sb.tool_executor,
        context=sb.context,
    )
    assert await_wf.status == WorkflowStatus.AWAITING_CONFIRMATION

    paused_rec = sb.workflow_service.resume(
        run_id=await_wf.run_id,
        tool_executor=sb.tool_executor,
        context=sb.context,
        confirmation_reference=await_wf.confirmation_reference,
    )
    assert paused_rec.status == WorkflowStatus.PAUSED_FOR_USER
    assert paused_rec.pending_step_id == "rename_notes"
    assert paused_rec.confirmation_reference
    assert (sb.approved_documents_dir / "notes.txt").is_file()

    resumed = sb.workflow_service.resume(
        run_id=paused_rec.run_id,
        tool_executor=sb.tool_executor,
        context=sb.context,
        step_confirmation_reference=paused_rec.confirmation_reference,
    )
    assert resumed.status == WorkflowStatus.COMPLETED
    assert not (sb.approved_documents_dir / "notes.txt").exists()
    assert (sb.approved_documents_dir / "notes_v2.txt").is_file()
