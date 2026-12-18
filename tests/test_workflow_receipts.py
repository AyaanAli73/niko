"""Tests for workflow receipts, bounded session history, and private log redaction."""

from __future__ import annotations

import logging
from pathlib import Path

import pytest

from jarvis_lite.tools.contracts import ToolRequest
from jarvis_lite.tools.workflow_control.errors import WorkflowControlError
from tests.fixtures.workflows.fixture_builder import build_workflow_sandbox


def test_session_scoped_bounded_receipts_and_status_history(tmp_path: Path) -> None:
    sb = build_workflow_sandbox(tmp_path)

    # Empty receipt raises cleanly
    with pytest.raises(WorkflowControlError) as exc_none:
        sb.workflow_service.status(run_ref="last", context=sb.context)
    assert exc_none.value.error_code == "WORKFLOW_RECEIPT_NOT_FOUND"

    # Run coding_workspace and open_selected_pdf
    sb.tool_executor.execute(
        ToolRequest(
            request_id="r1",
            tool_id="workflows.run",
            arguments={"workflow_id": "coding_workspace", "parameters": {}},
        ),
        sb.context,
    )
    sb.tool_executor.execute(
        ToolRequest(
            request_id="r2",
            tool_id="workflows.run",
            arguments={"workflow_id": "open_selected_pdf", "parameters": {"root": "downloads"}},
        ),
        sb.context,
    )

    last_st = sb.workflow_service.status(run_ref="last", context=sb.context)
    assert last_st["workflow_id"] == "open_selected_pdf"
    hist = sb.workflow_service.history(context=sb.context)
    assert len(hist) == 2

    # Different session cannot read another session's receipts
    other_ctx = sb.context.__class__(
        session_id="other_session_xyz",
        input_source=sb.context.input_source,
        config_snapshot=sb.context.config_snapshot,
    )
    with pytest.raises(WorkflowControlError):
        sb.workflow_service.status(run_ref="last", context=other_ctx)


def test_workflow_logs_exclude_private_project_paths_and_file_text(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    sb = build_workflow_sandbox(tmp_path)
    secret_proj = "SecretClientPortfolio99"
    with caplog.at_level(logging.INFO, logger="jarvis_lite.workflows"):
        prev = sb.workflow_service.preview(
            workflow_id="python_project_setup",
            parameters={"root": "projects", "project_name": secret_proj},
            context=sb.context,
        )
        sb.workflow_service.run(
            workflow_id="python_project_setup",
            parameters={"root": "projects", "project_name": secret_proj},
            tool_executor=sb.tool_executor,
            context=sb.context,
            confirmation_reference=prev["confirmation_reference"],
        )

    for rec in caplog.records:
        msg = rec.getMessage()
        assert secret_proj not in msg
        assert "Hello from JARVIS Lite!" not in msg
        assert str(sb.approved_projects_dir) not in msg
