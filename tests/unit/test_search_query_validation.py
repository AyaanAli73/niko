"""Unit tests for literal search query validation, length/UTF-8 limits, and Unicode preservation."""

from __future__ import annotations

import pytest

from jarvis_lite.tools.browser_control.search.errors import SearchQueryError
from jarvis_lite.tools.browser_control.search.query_validation import validate_search_query


@pytest.mark.unit
@pytest.mark.parametrize(
    "query",
    [
        "Python programming for beginners",
        "Python coding kaise sikhe",
        "पाइथन प्रोग्रामिंग कैसे सीखें",
        "Blender में 3D animation कैसे बनाएं",
        "C++ tutorial",
        "C# programming",
        "React & Node.js",
        "100% free coding course",
        'Python "list comprehension"',
        "open chrome",
        "shutdown computer",
        "<script>alert(1)</script>",
        "https://example.com",
        "python&other=value",
        "C%2B%2B",
        "a" * 300,
    ],
)
def test_valid_literal_queries_preserved(query: str) -> None:
    res = validate_search_query(query)
    assert res.is_valid is True
    assert res.raw_query == query


@pytest.mark.unit
@pytest.mark.parametrize(
    ("bad_query", "expected_code"),
    [
        ("", "SEARCH_QUERY_MISSING"),
        ("     ", "SEARCH_QUERY_MISSING"),
        ("hello\tworld", "SEARCH_QUERY_INVALID"),
        ("a" * 301, "SEARCH_QUERY_TOO_LONG"),
        ("अ" * 301, "SEARCH_QUERY_TOO_LONG"),
        # 250 Devanagari chars = 750 UTF-8 bytes passes 300/1200, while 200*3 + 201*3 > 1200 bytes when byte limit hit
        ("अ" * 401, "SEARCH_QUERY_TOO_LONG"),
        ("hello\x00world", "SEARCH_QUERY_INVALID"),
        ("hello\nworld", "SEARCH_QUERY_INVALID"),
        ("hello\rworld", "SEARCH_QUERY_INVALID"),
        ("bad\ud800surrogate", "SEARCH_QUERY_INVALID"),
    ],
)
def test_invalid_queries_rejected_cleanly(bad_query: str, expected_code: str) -> None:
    with pytest.raises(SearchQueryError) as exc:
        validate_search_query(bad_query)
    assert exc.value.error_code == expected_code


@pytest.mark.unit
def test_utf8_byte_cap_enforced_within_char_limit() -> None:
    # 450 UTF-8 bytes fails when max_utf8_bytes=400 even though char_length=150 <= 300
    with pytest.raises(SearchQueryError) as exc:
        validate_search_query("क" * 150, max_length=300, max_utf8_bytes=400)
    assert exc.value.error_code == "SEARCH_QUERY_TOO_LONG"
