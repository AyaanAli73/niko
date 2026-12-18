"""Tests for 1-based inclusive PDF page-range validation and budget limits."""

from __future__ import annotations

import pytest

from jarvis_lite.tools.document_control.errors import DocumentControlError
from jarvis_lite.tools.document_control.pdf.page_ranges import resolve_requested_pages


def test_one_based_page_and_inclusive_range_resolution() -> None:
    assert resolve_requested_pages(page=2, total_pages=5) == (2,)
    assert resolve_requested_pages(start_page=2, end_page=4, total_pages=5) == (2, 3, 4)
    assert resolve_requested_pages(start_page=3, total_pages=5) == (3,)
    # Bounded default when omitted
    assert resolve_requested_pages(total_pages=12, default_pages=3, max_pages_per_request=10) == (1, 2, 3)


def test_invalid_zero_negative_bool_mixed_and_reversed_ranges_rejected() -> None:
    for kwargs in (
        {"page": 0, "total_pages": 5},
        {"page": -1, "total_pages": 5},
        {"page": True, "total_pages": 5},
        {"start_page": True, "end_page": 2, "total_pages": 5},
        {"page": 1, "start_page": 1, "end_page": 2, "total_pages": 5},
        {"start_page": 4, "end_page": 2, "total_pages": 5},
    ):
        with pytest.raises(DocumentControlError) as exc:
            resolve_requested_pages(**kwargs)  # type: ignore[arg-type]
        assert exc.value.error_code == "INVALID_PAGE_RANGE"


def test_out_of_range_and_page_limit_checks() -> None:
    with pytest.raises(DocumentControlError) as exc_oor:
        resolve_requested_pages(page=6, total_pages=4)
    assert exc_oor.value.error_code == "PAGE_OUT_OF_RANGE"
    assert exc_oor.value.details["available_range"] == "1..4"

    with pytest.raises(DocumentControlError) as exc_span:
        resolve_requested_pages(start_page=1, end_page=15, total_pages=20, max_pages_per_request=10)
    assert exc_span.value.error_code == "PDF_PAGE_LIMIT_REACHED"

    with pytest.raises(DocumentControlError) as exc_doc_cap:
        resolve_requested_pages(page=1, total_pages=250, max_document_pages=200)
    assert exc_doc_cap.value.error_code == "PDF_PAGE_LIMIT_REACHED"
