"""Short-lived isolated PDF worker reading bounded JSON + raw bytes via stdin (never paths)."""

from __future__ import annotations

import io
import json
import sys
from typing import Any

from jarvis_lite.tools.document_control.errors import DocumentControlError
from jarvis_lite.tools.document_control.pdf.dependency import load_pypdf_module
from jarvis_lite.tools.document_control.pdf.extraction import extract_pages_from_reader
from jarvis_lite.tools.document_control.pdf.metadata import extract_pdf_metadata_from_reader
from jarvis_lite.tools.document_control.pdf.reader import validate_pdf_header_bytes
from jarvis_lite.tools.document_control.pdf.text_search import search_pdf_text_from_reader

MAX_HEADER_BYTES = 16_384
MAX_FALLBACK_PDF_BYTES = 52_428_800


def process_worker_payload(*, header: dict[str, Any], pdf_bytes: bytes) -> dict[str, Any]:
    """Execute one approved PDF inspection/extraction/search operation inside the isolated worker."""
    op = str(header.get("operation") or "").strip().lower()
    limits = header.get("limits") or {}
    doc_id = str(header.get("document_id") or "doc")
    max_input = min(int(limits.get("max_input_bytes", 10_485_760)), MAX_FALLBACK_PDF_BYTES)

    if len(pdf_bytes) > max_input:
        raise DocumentControlError("PDF_TOO_LARGE", f"Input exceeds worker max_input_bytes={max_input}.")

    hdr_ver = validate_pdf_header_bytes(pdf_bytes)
    pypdf_mod = load_pypdf_module()
    PdfReader = getattr(pypdf_mod, "PdfReader")

    try:
        reader = PdfReader(io.BytesIO(pdf_bytes), strict=False)
    except Exception as exc:  # noqa: BLE001
        raise DocumentControlError(
            "PDF_PARSE_FAILED",
            f"PDF parser failed to open document structure ({type(exc).__name__}).",
        ) from exc

    max_doc_pages = int(limits.get("max_document_pages", 200))
    if op == "metadata":
        data = extract_pdf_metadata_from_reader(reader, header_version=hdr_ver, max_document_pages=max_doc_pages)
        return {"ok": True, "operation": "metadata", "data": data}

    if op == "page_count":
        if bool(getattr(reader, "is_encrypted", False)):
            raise DocumentControlError(
                "PDF_ENCRYPTED",
                "PDF is encrypted or password-protected; page count extraction declined.",
            )
        cnt = len(reader.pages)
        return {"ok": True, "operation": "page_count", "data": {"page_count": cnt, "encrypted": False, "pdf_version": hdr_ver}}

    if op == "extract_text":
        data = extract_pages_from_reader(
            reader,
            document_id=doc_id,
            page=header.get("page"),
            start_page=header.get("start_page"),
            end_page=header.get("end_page"),
            max_characters=header.get("max_characters"),
            default_pages=int(limits.get("default_extract_pages", 3)),
            max_pages_per_request=int(limits.get("max_pages_per_request", 10)),
            max_document_pages=max_doc_pages,
            max_characters_per_page=int(limits.get("max_characters_per_page", 8000)),
            max_total_characters=int(limits.get("max_total_characters", 20000)),
        )
        return {"ok": True, "operation": "extract_text", "data": data}

    if op == "search_text":
        data = search_pdf_text_from_reader(
            reader,
            document_id=doc_id,
            query=str(header.get("query") or ""),
            start_page=header.get("start_page"),
            end_page=header.get("end_page"),
            case_sensitive=bool(header.get("case_sensitive", False)),
            whole_word=bool(header.get("whole_word", False)),
            match_limit=int(header.get("match_limit") or limits.get("max_search_matches", 20)),
            max_pages_per_request=int(limits.get("max_pages_per_request", 10)),
            max_document_pages=max_doc_pages,
            max_snippet_characters=int(limits.get("max_snippet_characters", 200)),
        )
        return {"ok": True, "operation": "search_text", "data": data}

    raise DocumentControlError("PDF_WORKER_PROTOCOL_ERROR", f"Unsupported worker operation '{op}'.")


def main() -> int:
    try:
        header_line = sys.stdin.buffer.readline(MAX_HEADER_BYTES + 1)
        if not header_line or len(header_line) > MAX_HEADER_BYTES:
            raise DocumentControlError("PDF_WORKER_PROTOCOL_ERROR", "Missing or oversized worker request header.")
        header = json.loads(header_line.decode("utf-8", errors="strict"))
        if not isinstance(header, dict):
            raise DocumentControlError("PDF_WORKER_PROTOCOL_ERROR", "Worker header must be a JSON object.")

        pdf_len = header.get("pdf_length")
        if isinstance(pdf_len, bool) or not isinstance(pdf_len, int) or pdf_len < 0 or pdf_len > MAX_FALLBACK_PDF_BYTES:
            raise DocumentControlError("PDF_WORKER_PROTOCOL_ERROR", "Invalid 'pdf_length' in worker header.")

        pdf_bytes = sys.stdin.buffer.read(pdf_len)
        if len(pdf_bytes) != pdf_len:
            raise DocumentControlError("PDF_WORKER_PROTOCOL_ERROR", "Incomplete PDF byte frame received by worker.")

        res = process_worker_payload(header=header, pdf_bytes=pdf_bytes)
        sys.stdout.buffer.write(json.dumps(res, ensure_ascii=False).encode("utf-8"))
        sys.stdout.buffer.flush()
        return 0
    except DocumentControlError as exc:
        err_out = {"ok": False, "error": exc.to_dict()}
        sys.stdout.buffer.write(json.dumps(err_out, ensure_ascii=False).encode("utf-8"))
        sys.stdout.buffer.flush()
        return 0
    except Exception as exc:  # noqa: BLE001
        err_out = {
            "ok": False,
            "error": {"error_code": "PDF_PARSE_FAILED", "message": f"Unexpected worker failure ({type(exc).__name__})."},
        }
        sys.stdout.buffer.write(json.dumps(err_out, ensure_ascii=False).encode("utf-8"))
        sys.stdout.buffer.flush()
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
