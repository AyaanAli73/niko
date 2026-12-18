"""Unit tests for SearchURLBuilder single-pass encoding, roundtrip decoding, and injection resistance."""

from __future__ import annotations

import pytest

from jarvis_lite.tools.browser_control.search.errors import SearchUrlError
from jarvis_lite.tools.browser_control.search.models import SearchProvider
from jarvis_lite.tools.browser_control.search.providers import GOOGLE_PROVIDER, YOUTUBE_PROVIDER
from jarvis_lite.tools.browser_control.search.url_builder import (
    build_search_url,
    verify_encoded_roundtrip,
)


@pytest.mark.unit
@pytest.mark.parametrize(
    ("provider", "query", "expected_url"),
    [
        (GOOGLE_PROVIDER, "Python tutorial", "https://www.google.com/search?q=Python+tutorial"),
        (YOUTUBE_PROVIDER, "Python tutorial", "https://www.youtube.com/results?search_query=Python+tutorial"),
        (GOOGLE_PROVIDER, "C++ tutorial", "https://www.google.com/search?q=C%2B%2B+tutorial"),
        (GOOGLE_PROVIDER, "React & Node.js", "https://www.google.com/search?q=React+%26+Node.js"),
        (GOOGLE_PROVIDER, "C# programming", "https://www.google.com/search?q=C%23+programming"),
        (GOOGLE_PROVIDER, "100% free course", "https://www.google.com/search?q=100%25+free+course"),
        (GOOGLE_PROVIDER, "python&other=value", "https://www.google.com/search?q=python%26other%3Dvalue"),
        (GOOGLE_PROVIDER, "C%2B%2B", "https://www.google.com/search?q=C%252B%252B"),
    ],
)
def test_search_url_encoding_exact_matches_and_roundtrip(
    provider: SearchProvider,
    query: str,
    expected_url: str,
) -> None:
    built = build_search_url(provider, query)
    assert built == expected_url
    ok, decoded = verify_encoded_roundtrip(built, provider.query_parameter_name, query)
    assert ok is True
    assert decoded == query


@pytest.mark.unit
@pytest.mark.parametrize(
    "unicode_query",
    [
        "पाइथन प्रोग्रामिंग कैसे सीखें",
        "Blender में 3D animation कैसे बनाएं",
        'Python "list comprehension" #1 & 100% free',
        "fragment#inject&hl=evil",
    ],
)
def test_unicode_and_injection_strings_roundtrip_without_mutation(unicode_query: str) -> None:
    url = build_search_url(GOOGLE_PROVIDER, unicode_query)
    assert url.startswith("https://www.google.com/search?q=")
    assert "#" not in url
    ok, decoded = verify_encoded_roundtrip(url, "q", unicode_query)
    assert ok is True
    assert decoded == unicode_query


@pytest.mark.unit
def test_search_url_max_length_enforced() -> None:
    with pytest.raises(SearchUrlError) as exc:
        build_search_url(GOOGLE_PROVIDER, "a" * 300, max_url_length=120)
    assert exc.value.error_code == "SEARCH_URL_INVALID"
