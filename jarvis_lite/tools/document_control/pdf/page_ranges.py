"""Strict 1-based page number and inclusive page-range validation."""

from __future__ import annotations

from typing import Any

from jarvis_lite.tools.document_control.errors import DocumentControlError


def _validate_positive_int(value: Any, *, label: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise DocumentControlError(
            "INVALID_PAGE_RANGE",
            f"'{label}' must be a positive integer (1-based indexing), got {type(value).__name__}.",
        )
    if value < 1:
        raise DocumentControlError(
            "INVALID_PAGE_RANGE",
            f"'{label}' must be >= 1 (1-based page numbering); got {value}.",
        )
    return value


def resolve_requested_pages(
    *,
    page: int | None = None,
    start_page: int | None = None,
    end_page: int | None = None,
    total_pages: int | None = None,
    default_pages: int = 3,
    max_pages_per_request: int = 10,
    max_document_pages: int = 200,
) -> tuple[int, ...]:
    """Resolve and validate 1-based inclusive page numbers cleanly without silent clamping."""
    if total_pages is not None and total_pages > max_document_pages:
        raise DocumentControlError(
            "PDF_PAGE_LIMIT_REACHED",
            f"PDF has {total_pages} pages, exceeding max_document_pages={max_document_pages}. Specify bounded page ranges.",
        )

    if page is not None:
        if start_page is not None or end_page is not None:
            raise DocumentControlError(
                "INVALID_PAGE_RANGE",
                "Specify either 'page' OR ('start_page', 'end_page'), not both.",
            )
        p = _validate_positive_int(page, label="page")
        if total_pages is not None and p > total_pages:
            raise DocumentControlError(
                "PAGE_OUT_OF_RANGE",
                f"Requested page {p} exceeds actual document page count (valid range: 1..{total_pages}).",
                details={"available_range": f"1..{total_pages}", "page_count": total_pages},
            )
        return (p,)

    if start_page is not None or end_page is not None:
        s = _validate_positive_int(start_page if start_page is not None else 1, label="start_page")
        e = _validate_positive_int(end_page if end_page is not None else s, label="end_page")
        if s > e:
            raise DocumentControlError(
                "INVALID_PAGE_RANGE",
                f"start_page ({s}) cannot be greater than end_page ({e}).",
            )
        if total_pages is not None:
            if s > total_pages or e > total_pages:
                raise DocumentControlError(
                    "PAGE_OUT_OF_RANGE",
                    f"Requested range {s}..{e} exceeds document page count (valid range: 1..{total_pages}).",
                    details={"available_range": f"1..{total_pages}", "page_count": total_pages},
                )
        span = e - s + 1
        if span > max_pages_per_request:
            raise DocumentControlError(
                "PDF_PAGE_LIMIT_REACHED",
                f"Requested {span} pages ({s}..{e}) exceeds max_pages_per_request={max_pages_per_request}.",
                details={"max_pages_per_request": max_pages_per_request},
            )
        return tuple(range(s, e + 1))

    # Bounded default page selection when user did not provide an explicit range
    if total_pages is not None:
        if total_pages == 0:
            return ()
        end_bound = min(total_pages, default_pages, max_pages_per_request)
    else:
        end_bound = min(default_pages, max_pages_per_request)
    return tuple(range(1, end_bound + 1))
