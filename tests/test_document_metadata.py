"""Tests for basic document metadata, status, and context management without parsing PDF contents."""

from __future__ import annotations

from pathlib import Path

from jarvis_lite.tools.document_control.models import DocumentMetadata, DocumentType
from tests.fixtures.documents.fixture_builder import build_document_sandbox


def test_get_metadata_on_pdf_reports_filesystem_properties_without_parsing_pdf(tmp_path: Path) -> None:
    sb = build_document_sandbox(
        tmp_path,
        downloads_open=False,
        downloads_pdf_extract=False,
        dependency_inspector=lambda: {"provider": "pypdf", "available": False, "version": None},
    )
    meta = sb.service.get_metadata(root="downloads", relative_path="sample_text.pdf")
    assert isinstance(meta, DocumentMetadata)
    assert meta.document_type == DocumentType.PDF
    assert meta.size_bytes > 0
    assert meta.capabilities["can_open_in_viewer"] is False
    assert meta.capabilities["can_inspect_pdf_metadata"] is False
    assert meta.capabilities["can_extract_pdf_text"] is False
    assert meta.capabilities["can_search_pdf_text"] is False


def test_get_metadata_on_text_and_service_status_and_clear_context(tmp_path: Path) -> None:
    sb = build_document_sandbox(
        tmp_path,
        dependency_inspector=lambda: {"provider": "pypdf", "available": False, "version": None},
    )
    meta = sb.service.get_metadata(root="downloads", relative_path="notes.txt")
    assert isinstance(meta, DocumentMetadata)
    assert meta.document_type == DocumentType.PLAIN_TEXT
    assert meta.capabilities["can_open_in_viewer"] is True
    assert meta.capabilities["can_read_plain_text"] is True
    assert meta.capabilities["can_extract_pdf_text"] is False

    status = sb.service.status()
    assert status["has_active_context"] is True
    assert status["current_document"]["relative_path"] == "notes.txt"
    assert status["pdf_dependency"]["available"] is False

    dry_meta = sb.service.get_metadata(root="downloads", relative_path="readme.md", dry_run=True)
    assert isinstance(dry_meta, dict)
    assert dry_meta["dry_run"] is True

    cleared = sb.service.clear_context()
    assert cleared == {"cleared": True, "has_active_context": False}
    assert sb.service.status()["has_active_context"] is False
