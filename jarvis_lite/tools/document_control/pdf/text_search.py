"""Deterministic literal Unicode text search across bounded PDF pages."""

from __future__ import annotations

import re
from typing import Any

from jarvis_lite.tools.document_control.errors import DocumentControlError
from jarvis_lite.tools.document_control.pdf.page_ranges import resolve_requested_pages


def _build_snippet(text: str, start: int, end: int, *, max_snippet_chars: int = 200) -> tuple[str, bool]:
    ctx = max(20, (max_snippet_chars - max(1, end - start)) // 2)
    s_idx = max(0, start - ctx)
    e_idx = min(len(text), end + ctx)
    snip = text[s_idx:e_idx].replace("\r", " ").replace("\n", " ")
    clipped = s_idx > 0 or e_idx < len(text)
    if len(snip) > max_snippet_chars:
        snip = snip[:max_snippet_chars]
        clipped = True
    if clipped:
        snip = f"...{snip}..." if s_idx > 0 else f"{snip}..."
    return snip, clipped


def _find_literal_positions(
    haystack: str,
    needle: str,
    *,
    case_sensitive: bool,
    whole_word: bool,
) -> list[tuple[int, int, str, bool]]:
    """Return list of (start_or_-1, end_or_-1, matched_slice, reliable_offsets)."""
    if case_sensitive:
        results: list[tuple[int, int, str, bool]] = []
        pos = 0
        while True:
            idx = haystack.find(needle, pos)
            if idx < 0:
                break
            end = idx + len(needle)
            if whole_word:
                left_ok = idx == 0 or not haystack[idx - 1].isalnum()
                right_ok = end >= len(haystack) or not haystack[end].isalnum()
                if not (left_ok and right_ok):
                    pos = idx + 1
                    continue
            results.append((idx, end, haystack[idx:end], True))
            pos = max(idx + 1, end)
        return results

    # Unicode case-insensitive search preserving original text; omit char offsets if casefold alters string length
    fold_hay = haystack.casefold()
    fold_needle = needle.casefold()
    if not fold_needle:
        return []
    same_len = len(fold_hay) == len(haystack)
    results = []
    pos = 0
    while True:
        idx = fold_hay.find(fold_needle, pos)
        if idx < 0:
            break
        end = idx + len(fold_needle)
        if whole_word:
            left_ok = idx == 0 or not fold_hay[idx - 1].isalnum()
            right_ok = end >= len(fold_hay) or not fold_hay[end].isalnum()
            if not (left_ok and right_ok):
                pos = idx + 1
                continue
        if same_len:
            results.append((idx, end, haystack[idx:end], True))
        else:
            # Derived fold representation length changed (e.g. 'ß'->'ss'): omit exact original offset cleanly
            results.append((idx, end, needle, False))
        pos = max(idx + 1, end)
    return results


def search_pdf_text_from_reader(
    reader: Any,
    *,
    document_id: str,
    query: str,
    start_page: int | None = None,
    end_page: int | None = None,
    case_sensitive: bool = False,
    whole_word: bool = False,
    match_limit: int = 20,
    max_pages_per_request: int = 10,
    max_document_pages: int = 200,
    max_snippet_characters: int = 200,
) -> dict[str, Any]:
    """Perform deterministic literal substring search (no regex execution) on PDF pages."""
    clean_q = query.strip() if query else ""
    if not clean_q:
        raise DocumentControlError("SEARCH_QUERY_MISSING", "Search query cannot be empty.")
    if len(clean_q) > 256:
        raise DocumentControlError("SEARCH_QUERY_TOO_LONG", "Search query exceeds 256 character limit.")

    if bool(getattr(reader, "is_encrypted", False)):
        raise DocumentControlError(
            "PDF_ENCRYPTED",
            "PDF is encrypted or password-protected; cannot search contents locally.",
        )

    total_pages = len(reader.pages)
    if total_pages == 0:
        return {
            "document_id": document_id,
            "page_count": 0,
            "searched_pages": [],
            "remaining_pages": [],
            "matches": [],
            "total_returned": 0,
            "match_limit_reached": False,
            "search_complete": True,
            "termination_reason": None,
            "warnings": [],
        }

    s_req = 1 if start_page is None else start_page
    e_req = min(total_pages, max_pages_per_request) if (start_page is None and end_page is None) else (end_page if end_page is not None else s_req)
    req_pages = resolve_requested_pages(
        start_page=s_req,
        end_page=e_req,
        total_pages=total_pages,
        default_pages=min(total_pages, max_pages_per_request),
        max_pages_per_request=max_pages_per_request,
        max_document_pages=max_document_pages,
    )

    matches_out: list[dict[str, Any]] = []
    searched_pages: list[int] = []
    warnings: list[str] = []
    limit_reached = False
    termination_reason: str | None = None
    _ = re  # regex strictly unused for safety (literal search only)

    for pnum in req_pages:
        if len(matches_out) >= match_limit:
            limit_reached = True
            termination_reason = "MATCH_LIMIT_REACHED"
            break
        searched_pages.append(pnum)
        try:
            raw_text = reader.pages[pnum - 1].extract_text()
            text = "" if raw_text is None else str(raw_text)
        except Exception as exc:  # noqa: BLE001
            warnings.append(f"Failed to extract page {pnum} during search ({type(exc).__name__}).")
            termination_reason = "PDF_SEARCH_INCOMPLETE"
            continue
        if not text:
            continue

        fold_src = text if case_sensitive else text.casefold()
        for start, end, matched_slice, reliable in _find_literal_positions(
            text, clean_q, case_sensitive=case_sensitive, whole_word=whole_word
        ):
            snip, clipped = _build_snippet(
                text if reliable else fold_src,
                start,
                end,
                max_snippet_chars=max_snippet_characters,
            )
            matches_out.append(
                {
                    "page_number": pnum,
                    "matched_text": matched_slice,
                    "snippet": snip,
                    "snippet_truncated": clipped,
                    "character_offset": start if reliable else None,
                }
            )
            if len(matches_out) >= match_limit:
                limit_reached = True
                termination_reason = "MATCH_LIMIT_REACHED"
                break

    remaining_pages = [p for p in req_pages if p not in searched_pages]
    # Note: search is complete across the *requested* scope only if remaining_pages==[] and no failures occurred,
    # AND warn if total_pages > len(req_pages) so user never believes untouched pages were searched!
    scope_complete = (len(remaining_pages) == 0) and (termination_reason is None)
    if total_pages > len(searched_pages):
        warnings.append(
            f"Searched {len(searched_pages)} of {total_pages} page(s); remaining pages were not inspected in this bounded call."
        )

    return {
        "document_id": document_id,
        "page_count": total_pages,
        "searched_pages": searched_pages,
        "remaining_pages": remaining_pages,
        "matches": matches_out,
        "total_returned": len(matches_out),
        "match_limit_reached": limit_reached,
        "search_complete": scope_complete and (len(searched_pages) == total_pages),
        "termination_reason": termination_reason,
        "warnings": warnings,
    }
