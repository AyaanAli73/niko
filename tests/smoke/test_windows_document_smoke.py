"""Controlled Windows smoke tests for Part 4.4 document & PDF operations (no live UI launches by default)."""

from __future__ import annotations

import platform

import pytest

from jarvis_lite.tools.document_control.associations import (
    probe_windows_registered_handler,
    verify_registered_handler_policy,
)
from jarvis_lite.tools.document_control.models import DocumentType
from jarvis_lite.tools.document_control.pdf.resource_limits import probe_job_object_support
from scripts.document_smoke_test import run_document_smoke
from scripts.pdf_extraction_smoke_test import run_pdf_extraction_smoke


@pytest.mark.smoke
def test_windows_document_and_pdf_read_only_smoke() -> None:
    doc_rep = run_document_smoke(run_live=False)
    assert doc_rep["status"] == "OK"
    assert doc_rep["live_viewer_mode"] is False
    assert doc_rep["pdf_matches_found"] >= 1
    assert doc_rep["outside_root_blocked"] is True

    pdf_rep = run_pdf_extraction_smoke()
    assert pdf_rep["job_object_controls"] is True
    assert pdf_rep["fake_pdf_header_rejected"] is True
    assert pdf_rep["valid_pdf_header_version"] == "1.4"
    assert pdf_rep["status"] in {"OK", "DEPENDENCY_UNAVAILABLE"}

    if platform.system() == "Windows":
        job = probe_job_object_support()
        assert job["supported"] is True

        txt_h = probe_windows_registered_handler(".txt")
        ok_txt, _ = verify_registered_handler_policy(doc_type=DocumentType.PLAIN_TEXT, handler=txt_h)
        assert ok_txt is True

        pdf_h = probe_windows_registered_handler(".pdf")
        ok_pdf, _ = verify_registered_handler_policy(doc_type=DocumentType.PDF, handler=pdf_h)
        assert ok_pdf is True
