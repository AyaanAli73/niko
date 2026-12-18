"""Worker-side untrusted PDF metadata & encryption inspection."""

from __future__ import annotations

import re
from typing import Any

from jarvis_lite.tools.document_control.errors import DocumentControlError

_CTRL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def sanitize_pdf_meta_value(value: Any, *, max_len: int = 256) -> str | None:
    """Clean control characters and cap lengths on document-supplied untrusted metadata."""
    if value is None:
        return None
    s = str(value).strip()
    if not s:
        return None
    s = _CTRL_RE.sub(" ", s).strip()
    if not s:
        return None
    if len(s) > max_len:
        return s[:max_len] + "..."
    return s


def extract_pdf_metadata_from_reader(
    reader: Any,
    *,
    header_version: str | None,
    max_document_pages: int = 200,
) -> dict[str, Any]:
    """Extract PDF page count, encryption status, and sanitized untrusted metadata."""
    warnings: list[str] = []
    encrypted = bool(getattr(reader, "is_encrypted", False))
    if encrypted:
        raise DocumentControlError(
            "PDF_ENCRYPTED",
            "PDF is encrypted or password-protected. JARVIS does not bypass passwords; open it manually in your PDF viewer.",
        )

    pages = getattr(reader, "pages", None)
    if pages is None:
        raise DocumentControlError("PDF_PARSE_FAILED", "PDF structure has no readable pages collection.")
    page_count = len(pages)
    if page_count > max_document_pages:
        warnings.append(f"Document contains {page_count} pages (exceeds max_document_pages={max_document_pages} for full extraction).")

    meta = getattr(reader, "metadata", None) or {}
    if not isinstance(meta, dict):
        # pypdf DocumentInformation is dict-like via .get
        def _g(k: str) -> Any:
            return getattr(meta, "get", lambda _k, d=None: d)(k)
    else:
        def _g(k: str) -> Any:
            return meta.get(k)

    raw_ver = getattr(reader, "pdf_header", None) or header_version
    pdf_ver = sanitize_pdf_meta_value(str(raw_ver).replace("%PDF-", ""), max_len=24) if raw_ver else None

    return {
        "page_count": page_count,
        "pdf_version": pdf_ver,
        "encrypted": False,
        "title": sanitize_pdf_meta_value(_g("/Title")),
        "author": sanitize_pdf_meta_value(_g("/Author")),
        "subject": sanitize_pdf_meta_value(_g("/Subject")),
        "creator": sanitize_pdf_meta_value(_g("/Creator")),
        "producer": sanitize_pdf_meta_value(_g("/Producer")),
        "creation_date": sanitize_pdf_meta_value(_g("/CreationDate")),
        "modification_date": sanitize_pdf_meta_value(_g("/ModDate")),
        "warnings": warnings,
    }
