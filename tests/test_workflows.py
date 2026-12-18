"""Complete Phase 04 End-to-End Checkpoint & Exit-Gate Tests (Sections 72-75)."""

from __future__ import annotations

from pathlib import Path

from jarvis_lite.tools.contracts import ToolRequest
from jarvis_lite.tools.workflow_control.models import WorkflowStatus
from tests.fixtures.workflows.fixture_builder import build_workflow_sandbox


def test_complete_phase04_end_to_end_checkpoint_and_boundary_suite(tmp_path: Path) -> None:
    sb = build_workflow_sandbox(tmp_path, verify_document_open_in_sandbox=True)

    # 1. PDF search -> open selected PDF workflow
    wf_pdf = sb.workflow_service.run(
        workflow_id="open_selected_pdf",
        parameters={"root": "downloads", "index": 1},
        tool_executor=sb.tool_executor,
        context=sb.context,
    )
    assert wf_pdf.status in {WorkflowStatus.COMPLETED, WorkflowStatus.COMPLETED_WITH_WARNINGS}
    assert any("sample_document.pdf" in d for d in sb.opened_documents)

    # 2. Approved project folder + exclusive main.py + starter text + editor workflow
    prev = sb.workflow_service.preview(
        workflow_id="python_project_setup",
        parameters={"root": "projects", "project_name": "ExitProject"},
        context=sb.context,
    )
    wf_py = sb.workflow_service.run(
        workflow_id="python_project_setup",
        parameters={"root": "projects", "project_name": "ExitProject"},
        tool_executor=sb.tool_executor,
        context=sb.context,
        confirmation_reference=prev["confirmation_reference"],
    )
    assert wf_py.status == WorkflowStatus.COMPLETED
    assert (sb.approved_projects_dir / "ExitProject" / "main.py").is_file()

    # 3. Traverse / overwrite / collision / unauthorized replacement protections
    trav = sb.tool_executor.execute(
        ToolRequest(
            request_id="p4_trav",
            tool_id="files.create_folder",
            arguments={"root": "projects", "relative_parent": "..", "name": "Escape"},
        ),
        sb.context,
    )
    assert trav.status.value == "failed"

    coll_folder = sb.tool_executor.execute(
        ToolRequest(
            request_id="p4_coll_d",
            tool_id="files.create_folder",
            arguments={"root": "projects", "name": "ExitProject"},
        ),
        sb.context,
    )
    assert coll_folder.status.value == "failed"
    assert coll_folder.error_code == "DESTINATION_ALREADY_EXISTS"

    coll_file = sb.tool_executor.execute(
        ToolRequest(
            request_id="p4_coll_f",
            tool_id="files.create_text",
            arguments={"root": "documents", "name": "notes.txt", "text": "No overwrite!"},
        ),
        sb.context,
    )
    assert coll_file.status.value == "failed"

    unauth_rep = sb.tool_executor.execute(
        ToolRequest(
            request_id="p4_rep",
            tool_id="files.replace_content",
            arguments={"root": "projects", "relative_path": "ExistingProject/main.py", "text": "wiped"},
        ),
        sb.context,
    )
    assert unauth_rep.status.value in {"failed", "needs_confirmation"}
    assert (sb.approved_projects_dir / "ExistingProject" / "main.py").read_bytes() == sb.existing_project_main_bytes
    assert (sb.outside_dir / "must_not_change.txt").read_bytes() == sb.outside_bytes
