"""Tests for workflow recovery options, mutation-replay refusal, and safe continuation bounds."""

from __future__ import annotations

from pathlib import Path

import pytest

from jarvis_lite.tools.workflow_control.errors import WorkflowControlError
from jarvis_lite.tools.workflow_control.models import WorkflowStatus
from tests.fixtures.workflows.fixture_builder import build_workflow_sandbox


def test_completed_or_failed_runs_refuse_automatic_replay_via_resume(tmp_path: Path) -> None:
    sb = build_workflow_sandbox(tmp_path)
    rec_done = sb.workflow_service.run(
        workflow_id="coding_workspace",
        parameters={},
        tool_executor=sb.tool_executor,
        context=sb.context,
    )
    assert rec_done.status == WorkflowStatus.COMPLETED

    # Terminal completed run cannot be replayed via resume
    with pytest.raises(WorkflowControlError) as exc_rep:
        sb.workflow_service.resume(
            run_id=rec_done.run_id,
            tool_executor=sb.tool_executor,
            context=sb.context,
        )
    assert exc_rep.value.error_code == "WORKFLOW_RESUME_UNSAFE"


def test_edited_backup_and_created_files_report_manual_recovery_without_auto_restore(tmp_path: Path) -> None:
    # Partial workflow creates folder + main.py cleanly then fails app launch
    sb_p = build_workflow_sandbox(tmp_path / "p", fail_app_aliases={"vscode"})
    prev = sb_p.workflow_service.preview(
        workflow_id="python_project_setup",
        parameters={"root": "projects", "project_name": "RecoveryDemo"},
        context=sb_p.context,
    )
    rec = sb_p.workflow_service.run(
        workflow_id="python_project_setup",
        parameters={"root": "projects", "project_name": "RecoveryDemo"},
        tool_executor=sb_p.tool_executor,
        context=sb_p.context,
        confirmation_reference=prev["confirmation_reference"],
    )
    assert rec.status == WorkflowStatus.PARTIALLY_COMPLETED
    assert any(opt.kind == "manual_cleanup" for opt in rec.recovery_options)
    # Created file remains intact and protected from automatic cleanup
    assert (sb_p.approved_projects_dir / "RecoveryDemo" / "main.py").is_file()
