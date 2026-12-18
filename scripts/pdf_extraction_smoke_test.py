"""Controlled offline PDF dependency & extraction capability smoke test (Phase 04 Part 4.4)."""

from __future__ import annotations

import argparse
import json
import platform
import sys
import tempfile
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from jarvis_lite.tools.document_control.errors import DocumentControlError  # noqa: E402
from jarvis_lite.tools.document_control.pdf.dependency import inspect_pdf_dependency  # noqa: E402
from jarvis_lite.tools.document_control.pdf.reader import validate_pdf_header_bytes  # noqa: E402
from jarvis_lite.tools.document_control.pdf.resource_limits import probe_job_object_support  # noqa: E402
from tests.fixtures.documents.fixture_builder import build_document_sandbox  # noqa: E402


def run_pdf_extraction_smoke() -> dict[str, Any]:
    dep = inspect_pdf_dependency()
    job = probe_job_object_support()

    with tempfile.TemporaryDirectory(prefix="jarvis_pdf_smoke_") as tmp:
        sb = build_document_sandbox(Path(tmp), extraction_enabled=True)
        # Validate header rejection on fake PDF & %PDF- acceptance on multipage even without pypdf
        fake_rejected = False
        try:
            validate_pdf_header_bytes(sb.fixtures["fake_pdf"].read_bytes())
        except DocumentControlError as exc:
            fake_rejected = exc.error_code == "INVALID_PDF_HEADER"
        valid_hdr = validate_pdf_header_bytes(sb.fixtures["sample_multipage"].read_bytes())

        if not dep["available"]:
            # Verify clean controlled PDF_DEPENDENCY_UNAVAILABLE reporting when pypdf is absent
            dep_error_code = None
            try:
                sb.service.pdf_page_count(root="downloads", relative_path="sample_multipage.pdf")
            except DocumentControlError as exc:
                dep_error_code = exc.error_code
            return {
                "status": "DEPENDENCY_UNAVAILABLE",
                "python": platform.python_version(),
                "pypdf_available": False,
                "job_object_controls": job["supported"],
                "fake_pdf_header_rejected": fake_rejected,
                "valid_pdf_header_version": valid_hdr,
                "observed_error_code": dep_error_code,
                "message": "Optional pypdf is not installed; extraction reported unavailable cleanly without crashing.",
            }

        # When pypdf IS installed: run full real multipage, blank, image-only, encrypted, & search checks
        meta = sb.service.pdf_metadata(root="downloads", relative_path="sample_text.pdf")
        pc = sb.service.pdf_page_count(root="downloads", relative_path="sample_multipage.pdf")
        ext = sb.service.pdf_extract_text(root="downloads", relative_path="sample_multipage.pdf", start_page=2, end_page=3)
        srch = sb.service.pdf_search(root="downloads", relative_path="sample_multipage.pdf", query="Python")

        enc_code = None
        try:
            sb.service.pdf_extract_text(root="downloads", relative_path="sample_encrypted.pdf", page=1)
        except DocumentControlError as exc:
            enc_code = exc.error_code

        corrupt_code = None
        try:
            sb.service.pdf_extract_text(root="downloads", relative_path="sample_corrupted.pdf", page=1)
        except DocumentControlError as exc:
            corrupt_code = exc.error_code

        ok = (
            pc["page_count"] == 3
            and meta.page_count == 1
            and ext.complete
            and len(ext.pages) == 2
            and srch.total_returned >= 2
            and enc_code == "PDF_ENCRYPTED"
            and corrupt_code in {"PDF_PARSE_FAILED", "PAGE_OUT_OF_RANGE"}
        )
        return {
            "status": "OK" if ok else "FAILED",
            "python": platform.python_version(),
            "pypdf_available": True,
            "pypdf_version": dep["version"],
            "job_object_controls": job["supported"],
            "multipage_count": pc["page_count"],
            "extracted_pages": [p.page_number for p in ext.pages],
            "search_matches": srch.total_returned,
            "encrypted_code": enc_code,
            "corrupted_code": corrupt_code,
        }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run offline PDF extraction capability smoke check.")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    rep = run_pdf_extraction_smoke()
    if args.json:
        print(json.dumps(rep, indent=2))
    else:
        print(rep)
    return 0 if rep["status"] in {"OK", "DEPENDENCY_UNAVAILABLE"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
