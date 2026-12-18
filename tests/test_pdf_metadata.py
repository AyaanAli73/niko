"""Tests for PDF metadata & page count behavior (missing pypdf + mocked-parser worker payloads)."""

from __future__ import annotations

import types
from pathlib import Path
from unittest.mock import patch

import pytest

from jarvis_lite.tools.document_control.errors import DocumentControlError
from jarvis_lite.tools.document_control.pdf.reader import read_immutable_pdf_snapshot
from jarvis_lite.tools.document_control.pdf.worker import process_worker_payload
from tests.fixtures.documents.fixture_builder import build_document_sandbox


def test_missing_pypdf_reports_pdf_dependency_unavailable_cleanly(tmp_path: Path) -> None:
    sb = build_document_sandbox(
        tmp_path,
        dependency_inspector=lambda: {"provider": "pypdf", "available": False, "version": None},
    )
    with pytest.raises(DocumentControlError) as exc_meta:
        sb.service.pdf_metadata(root="downloads", relative_path="sample_text.pdf")
    assert exc_meta.value.error_code == "PDF_DEPENDENCY_UNAVAILABLE"

    with pytest.raises(DocumentControlError) as exc_cnt:
        sb.service.pdf_page_count(root="downloads", relative_path="sample_text.pdf")
    assert exc_cnt.value.error_code == "PDF_DEPENDENCY_UNAVAILABLE"


def test_fake_or_corrupted_pdf_header_rejected_before_parser(tmp_path: Path) -> None:
    sb = build_document_sandbox(
        tmp_path,
        dependency_inspector=lambda: {"provider": "pypdf", "available": True, "version": "7.3.1"},
    )
    target = sb.service.target_resolver.resolve(operation="pdf_inspect", root="downloads", relative_path="fake_pdf.pdf")
    with pytest.raises(DocumentControlError) as exc_hdr:
        read_immutable_pdf_snapshot(target, max_input_bytes=10_485_760)
    assert exc_hdr.value.error_code == "INVALID_PDF_HEADER"


def test_mocked_pypdf_worker_extracts_metadata_and_blocks_encrypted_pdf(tmp_path: Path) -> None:
    sb = build_document_sandbox(tmp_path)
    text_bytes = sb.fixtures["sample_text"].read_bytes()
    enc_bytes = sb.fixtures["sample_encrypted"].read_bytes()

    class _FakeReader:
        def __init__(self, stream: object, strict: bool = False) -> None:
            raw = stream.read()  # type: ignore[attr-defined]
            self.pdf_header = "%PDF-1.4"
            self.is_encrypted = b"/Encrypt" in raw
            self.pages = [object(), object()]
            self.metadata = {
                "/Title": "Sample Report\x00",
                "/Author": "Test Author",
                "/CreationDate": "D:20260101000000Z",
            }

    fake_pypdf = types.SimpleNamespace(PdfReader=_FakeReader)
    with patch("jarvis_lite.tools.document_control.pdf.worker.load_pypdf_module", return_value=fake_pypdf):
        res_meta = process_worker_payload(
            header={"operation": "metadata", "document_id": "d1", "limits": {"max_input_bytes": 1048576}},
            pdf_bytes=text_bytes,
        )
        assert res_meta["ok"] is True
        assert res_meta["data"]["page_count"] == 2
        assert res_meta["data"]["pdf_version"] == "1.4"
        assert res_meta["data"]["title"] == "Sample Report"
        assert res_meta["data"]["author"] == "Test Author"

        res_cnt = process_worker_payload(
            header={"operation": "page_count", "document_id": "d1", "limits": {"max_input_bytes": 1048576}},
            pdf_bytes=text_bytes,
        )
        assert res_cnt["data"]["page_count"] == 2

        with pytest.raises(DocumentControlError) as exc_enc:
            process_worker_payload(
                header={"operation": "metadata", "document_id": "d2", "limits": {"max_input_bytes": 1048576}},
                pdf_bytes=enc_bytes,
            )
        assert exc_enc.value.error_code == "PDF_ENCRYPTED"
