"""Worker-side page & page-range extraction preserving boundaries, limits, and scanned/blank hints."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from jarvis_lite.tools.document_control.errors import DocumentControlError
from jarvis_lite.tools.document_control.models import PageExtractionStatus
from jarvis_lite.tools.document_control.pdf.page_ranges import resolve_requested_pages


def _classify_empty_page(page_obj: Any) -> tuple[PageExtractionStatus, list[str]]:
    """Distinguish scanned image-only pages from blank pages conservatively using PDF resources."""
    warnings: list[str] = []
    has_images = False
    try:
        imgs = getattr(page_obj, "images", None)
        if imgs is not None and len(imgs) > 0:
            has_images = True
    except Exception:  # noqa: BLE001
        has_images = False

    if not has_images:
        try:
            res = page_obj.get("/Resources") if hasattr(page_obj, "get") else None
            if hasattr(res, "get"):
                xobj = res.get("/XObject")
                if xobj:
                    has_images = True
        except Exception:  # noqa: BLE001
            pass

    if has_images:
        warnings.append("Page contains image object(s) but no extractable text layer; it may be scanned (OCR belongs to Phase 08).")
        return PageExtractionStatus.IMAGE_ONLY_SUSPECTED, warnings
    warnings.append("Page yielded no extractable text (blank page or unsupported font encoding).")
    return PageExtractionStatus.EMPTY_TEXT, warnings


def extract_pages_from_reader(
    reader: Any,
    *,
    document_id: str,
    page: int | None = None,
    start_page: int | None = None,
    end_page: int | None = None,
    max_characters: int | None = None,
    default_pages: int = 3,
    max_pages_per_request: int = 10,
    max_document_pages: int = 200,
    max_characters_per_page: int = 8000,
    max_total_characters: int = 20000,
) -> dict[str, Any]:
    """Extract requested 1-based inclusive pages with per-page & total character budgets."""
    if bool(getattr(reader, "is_encrypted", False)):
        raise DocumentControlError(
            "PDF_ENCRYPTED",
            "PDF is encrypted or password-protected; automatic decryption is forbidden.",
        )

    total_pages = len(reader.pages)
    req_pages = resolve_requested_pages(
        page=page,
        start_page=start_page,
        end_page=end_page,
        total_pages=total_pages,
        default_pages=default_pages,
        max_pages_per_request=max_pages_per_request,
        max_document_pages=max_document_pages,
    )

    total_budget = min(int(max_characters), max_total_characters) if max_characters else max_total_characters
    total_used = 0
    processed: list[int] = []
    succeeded: list[int] = []
    failed: list[int] = []
    pages_out: list[dict[str, Any]] = []
    global_warnings: list[str] = []
    truncated_any = False
    termination_reason: str | None = None
    now_utc = datetime.now(timezone.utc).isoformat(timespec="seconds")

    for pnum in req_pages:
        if total_used >= total_budget:
            termination_reason = "PDF_TEXT_TRUNCATED"
            truncated_any = True
            global_warnings.append(f"Stopped after reaching total character budget ({total_budget} chars).")
            break

        processed.append(pnum)
        try:
            page_obj = reader.pages[pnum - 1]
            raw_text = page_obj.extract_text()
            text = "" if raw_text is None else str(raw_text)
        except Exception as exc:  # noqa: BLE001
            failed.append(pnum)
            pages_out.append(
                {
                    "document_id": document_id,
                    "page_number": pnum,
                    "text": "",
                    "character_count": 0,
                    "extraction_status": PageExtractionStatus.PAGE_EXTRACTION_FAILED.value,
                    "truncated": False,
                    "warnings": [f"Page extraction failed ({type(exc).__name__})."],
                    "observed_at_utc": now_utc,
                }
            )
            continue

        if not text.strip():
            empty_status, p_warn = _classify_empty_page(page_obj)
            succeeded.append(pnum)
            pages_out.append(
                {
                    "document_id": document_id,
                    "page_number": pnum,
                    "text": "",
                    "character_count": 0,
                    "extraction_status": empty_status.value,
                    "truncated": False,
                    "warnings": p_warn,
                    "observed_at_utc": now_utc,
                }
            )
            continue

        remaining_budget = max(0, total_budget - total_used)
        page_cap = min(max_characters_per_page, remaining_budget)
        p_trunc = False
        p_warnings: list[str] = []
        out_text = text
        if len(out_text) > page_cap:
            out_text = out_text[:page_cap]
            p_trunc = True
            truncated_any = True
            p_warnings.append(f"Page {pnum} text truncated to {page_cap} characters.")

        total_used += len(out_text)
        succeeded.append(pnum)
        pages_out.append(
            {
                "document_id": document_id,
                "page_number": pnum,
                "text": out_text,
                "character_count": len(out_text),
                "extraction_status": (
                    PageExtractionStatus.PARTIAL_TEXT.value
                    if p_trunc
                    else PageExtractionStatus.TEXT_EXTRACTED.value
                ),
                "truncated": p_trunc,
                "warnings": p_warnings,
                "observed_at_utc": now_utc,
            }
        )

    remaining_pages = [p for p in req_pages if p not in processed]
    complete = (len(remaining_pages) == 0) and (len(failed) == 0)
    if all(p["character_count"] == 0 for p in pages_out) and pages_out and not failed:
        global_warnings.append("NO_EXTRACTABLE_TEXT: selected page(s) contained no extractable readable text.")

    return {
        "document_id": document_id,
        "page_count": total_pages,
        "requested_pages": list(req_pages),
        "processed_pages": processed,
        "succeeded_pages": succeeded,
        "failed_pages": failed,
        "remaining_pages": remaining_pages,
        "pages": pages_out,
        "complete": complete,
        "truncated": truncated_any,
        "termination_reason": termination_reason,
        "warnings": global_warnings,
    }
