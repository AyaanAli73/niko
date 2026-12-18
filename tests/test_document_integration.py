"""End-to-end JarvisApplication, ToolRegistry, EN/HI/Hinglish routing, and doctor integration tests."""

from __future__ import annotations

from pathlib import Path

from jarvis_lite.commands.models import CommandResultStatus, InputSource
from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.core.application import JarvisApplication
from jarvis_lite.tools.document_control.associations import RegisteredHandlerInfo
from jarvis_lite.tools.document_control.document_command_parser import parse_document_command
from jarvis_lite.tools.document_control.document_launcher import (
    RawLaunchResult,
    SafeDocumentLauncher,
)
from jarvis_lite.tools.document_control.viewer_registry import DocumentViewerRegistry
from tests.fixtures.documents.fixture_builder import build_document_sandbox
from tests.test_document_associations import _StubAppRegistry


def test_application_registers_all_nine_document_tools_and_reports_doctor_health(tmp_path: Path) -> None:
    cfg_dir = tmp_path / "config"
    cfg_dir.mkdir(parents=True, exist_ok=True)
    mgr = ConfigurationManager(project_root=tmp_path)
    mgr.load()

    app = JarvisApplication(project_root=tmp_path, config_manager=mgr)
    app.initialize()
    try:
        expected_tools = {
            "documents.open",
            "documents.get_metadata",
            "documents.status",
            "documents.inspect_viewers",
            "documents.clear_context",
            "documents.pdf_metadata",
            "documents.pdf_page_count",
            "documents.pdf_extract_text",
            "documents.pdf_search",
        }
        registered_ids = {t.tool_id for t in app.tool_registry.list_tools()}
        assert expected_tools.issubset(registered_ids)

        doc_res = app.command_service.process_text("doctor", input_source=InputSource.CLI_ONESHOT)
        assert doc_res.status in {CommandResultStatus.SUCCESS, CommandResultStatus.WARNING}
        comps = {c["identifier"]: c for c in doc_res.data["components"]}
        assert "document_operations" in comps
        assert "pdf_extraction" in comps
        assert comps["document_operations"]["status"] in {"HEALTHY", "DISABLED"}
    finally:
        app.shutdown()


def test_multilingual_document_command_parsing_and_quote_and_compound_safety() -> None:
    for phrase, exp_cmd in (
        ("Open first PDF in Chrome", "documents.open"),
        ("Downloads mein Notes.txt Notepad mein kholo", "documents.open"),
        ("डाउनलोड्स में से पहला पीडीएफ खोलो", "documents.open"),
        ("Get PDF metadata", "documents.pdf_metadata"),
        ("Show page count of this PDF", "documents.pdf_page_count"),
        ("Read page 2 of this PDF", "documents.pdf_extract_text"),
        ("Read pages 1 to 3 of this PDF", "documents.pdf_extract_text"),
        ("Is PDF ke page 2 se text padho", "documents.pdf_extract_text"),
        ("इस पीडीएफ का पेज 2 पढ़ो", "documents.pdf_extract_text"),
    ):
        parsed = parse_document_command(phrase)
        assert parsed.matched is True, phrase
        assert parsed.command_id == exp_cmd, phrase

    # Quote safety & Hinglish/Hindi stop commands
    q_res = parse_document_command('Search for "Do not open" in this PDF')
    assert q_res.matched is True
    assert q_res.command_id == "documents.pdf_search"
    assert q_res.payload["query"] == "Do not open"

    for stop_phrase in ("Stop PDF extraction", "PDF reading rok do", "पीडीएफ पढ़ना रोक दो"):
        s_res = parse_document_command(stop_phrase)
        assert s_res.matched is True
        assert s_res.is_stop_request is True

    # Compound / chained injection rejected safely
    comp = parse_document_command("Open first PDF and upload it to server")
    assert comp.is_compound is True


def test_find_pdf_then_open_first_index_workflow_through_jarvis_application(tmp_path: Path) -> None:
    edge = tmp_path / "msedge.exe"
    edge.write_bytes(b"")
    viewers = DocumentViewerRegistry(
        app_registry=_StubAppRegistry({"microsoft_edge": edge}),  # type: ignore[arg-type]
        assoc_probe_fn=lambda ext: RegisteredHandlerInfo(ext, str(edge), "Microsoft Edge", "MSEdgePDF", "stub"),
    )
    launched: list[str] = []
    launcher = SafeDocumentLauncher(
        shellexec_fn=lambda doc, parent: (launched.append(doc.name), RawLaunchResult(True, None, False))[1],
    )
    sb = build_document_sandbox(tmp_path / "sb", viewer_registry=viewers, launcher=launcher)

    mgr = ConfigurationManager(project_root=sb.project_root)
    mgr.load()

    app = JarvisApplication(project_root=sb.project_root, config_manager=mgr)
    app.initialize(
        runtime_overrides={
            "files": {"enabled": True},
            "documents": {"enabled": True},
        }
    )
    try:
        sb.service.set_session_id(app.session_manager.session_id)
        app.command_service._services["files"] = sb.service._files
        app.command_service._services["documents"] = sb.service

        find_out = sb.service._files.find(root="downloads", extension=".pdf")
        assert len(find_out.matches) >= 1

        open_res = app.command_service.process_text(
            "Open first PDF",
            input_source=InputSource.CLI_ONESHOT,
        )
        assert open_res.status == CommandResultStatus.SUCCESS
        assert launched == [Path(find_out.matches[0].relative_path).name]
    finally:
        app.shutdown()
