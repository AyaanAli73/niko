"""Tests for UndoEligibilityService assessment and single confirmed rename-back compensation."""

from __future__ import annotations

from pathlib import Path

import pytest

from jarvis_lite.tools.workflow_control.errors import WorkflowControlError
from jarvis_lite.tools.workflow_control.models import UndoEligibilityCategory, WorkflowStatus
from jarvis_lite.tools.workflow_control.schema import parse_and_validate_workflow_dict
from tests.fixtures.workflows.fixture_builder import build_workflow_sandbox


def _register_rename_wf(sb) -> None:  # type: ignore[no-untyped-def]
    defn = parse_and_validate_workflow_dict(
        {
            "schema_version": 1,
            "workflow_id": "rename_notes_wf",
            "version": 1,
            "display_name": "Rename Notes",
            "parameters": {},
            "confirmation_policy": {"required_for_mutations": False, "always_required": False},
            "steps": [
                {
                    "step_id": "rn_step",
                    "display_name": "Rename notes.txt",
                    "tool_id": "files.rename_file",
                    "arguments": {
                        "root": "documents",
                        "source_relative_path": "notes.txt",
                        "new_name": "notes_renamed.txt",
                    },
                    "verification_required": True,
                }
            ],
        },
        tool_registry=sb.tool_registry,
    )
    sb.workflow_service.registry.register(defn)


def test_rename_compensation_requires_confirmation_creates_separate_receipt_and_blocks_conflicts(tmp_path: Path) -> None:
    sb = build_workflow_sandbox(tmp_path)
    _register_rename_wf(sb)

    aw1 = sb.workflow_service.run(
        workflow_id="rename_notes_wf",
        parameters={},
        tool_executor=sb.tool_executor,
        context=sb.context,
    )
    assert aw1.status == WorkflowStatus.AWAITING_CONFIRMATION
    p1 = sb.workflow_service.resume(
        run_id=aw1.run_id,
        tool_executor=sb.tool_executor,
        context=sb.context,
        confirmation_reference=aw1.confirmation_reference,
    )
    assert p1.status == WorkflowStatus.PAUSED_FOR_USER
    rec = sb.workflow_service.resume(
        run_id=p1.run_id,
        tool_executor=sb.tool_executor,
        context=sb.context,
        step_confirmation_reference=p1.confirmation_reference,
    )
    assert rec.status == WorkflowStatus.COMPLETED
    assert (sb.approved_documents_dir / "notes_renamed.txt").is_file()

    # Preview undo finds eligible rename reversal
    u_prev = sb.workflow_service.preview_undo(run_ref=rec.run_id, context=sb.context)
    assert u_prev["executable_compensation_count"] == 1
    opt = u_prev["executable_options"][0]
    assert opt["category"] == UndoEligibilityCategory.REVERSIBLE_WITH_VALIDATION.value

    # Collision check: creating notes.txt before undo blocks compensation cleanly
    (sb.approved_documents_dir / "notes.txt").write_text("Occupying original name!", encoding="utf-8")
    u_conflict = sb.workflow_service.preview_undo(run_ref=rec.run_id, context=sb.context)
    assert u_conflict["executable_compensation_count"] == 0
    with pytest.raises(WorkflowControlError) as exc_conf:
        sb.workflow_service.execute_undo(
            run_ref=rec.run_id,
            undo_id=opt["undo_id"],
            tool_executor=sb.tool_executor,
            context=sb.context,
        )
    assert exc_conf.value.error_code == "WORKFLOW_UNDO_CONFLICT"

    # Remove blocker and run confirmed compensation cleanly
    (sb.approved_documents_dir / "notes.txt").unlink()
    u_need_conf = sb.workflow_service.execute_undo(
        run_ref=rec.run_id,
        undo_id=opt["undo_id"],
        tool_executor=sb.tool_executor,
        context=sb.context,
    )
    assert u_need_conf.status == "NEEDS_CONFIRMATION"
    t_conf = u_need_conf.observed_state["tool_confirmation_reference"]

    u_done = sb.workflow_service.execute_undo(
        run_ref=rec.run_id,
        undo_id=opt["undo_id"],
        tool_executor=sb.tool_executor,
        context=sb.context,
        confirmation_reference=t_conf,
    )
    assert u_done.status == "VERIFIED"
    assert (sb.approved_documents_dir / "notes.txt").is_file()
    assert not (sb.approved_documents_dir / "notes_renamed.txt").exists()


def test_created_project_files_never_auto_deleted_by_execute_undo(tmp_path: Path) -> None:
    sb = build_workflow_sandbox(tmp_path)
    prev = sb.workflow_service.preview(
        workflow_id="python_project_setup",
        parameters={"root": "projects", "project_name": "KeepSafe"},
        context=sb.context,
    )
    rec = sb.workflow_service.run(
        workflow_id="python_project_setup",
        parameters={"root": "projects", "project_name": "KeepSafe"},
        tool_executor=sb.tool_executor,
        context=sb.context,
        confirmation_reference=prev["confirmation_reference"],
    )
    main_py = sb.approved_projects_dir / "KeepSafe" / "main.py"
    # Even if user edits main.py, undo preview stays manual-only and execute_undo refuses auto-delete
    main_py.write_text("# User edits preserved\n", encoding="utf-8")
    u_prev = sb.workflow_service.preview_undo(run_ref=rec.run_id, context=sb.context)
    assert u_prev["executable_compensation_count"] == 0
    bad_id = u_prev["non_executable_or_manual"][0]["undo_id"]

    with pytest.raises(WorkflowControlError) as exc_unsup:
        sb.workflow_service.execute_undo(
            run_ref=rec.run_id,
            undo_id=bad_id,
            tool_executor=sb.tool_executor,
            context=sb.context,
        )
    assert exc_unsup.value.error_code == "WORKFLOW_UNDO_UNSUPPORTED"
    assert main_py.read_text(encoding="utf-8") == "# User edits preserved\n"
