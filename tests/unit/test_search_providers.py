"""Unit tests for SearchProviderRegistry, defaults, aliases, and definition safety."""

from __future__ import annotations

import pytest

from jarvis_lite.tools.browser_control.search.errors import SearchProviderError
from jarvis_lite.tools.browser_control.search.models import SearchProvider
from jarvis_lite.tools.browser_control.search.providers import (
    GOOGLE_PROVIDER,
    YOUTUBE_PROVIDER,
    SearchProviderRegistry,
    validate_provider_definition,
)


@pytest.mark.unit
def test_provider_catalog_defaults_and_aliases() -> None:
    reg = SearchProviderRegistry(default_provider_id="google")
    assert reg.get_default_provider().provider_id == "google"
    assert reg.get_provider("google") == GOOGLE_PROVIDER
    assert reg.get_provider("youtube") == YOUTUBE_PROVIDER
    assert reg.resolve_provider_alias("गूगल").provider_id == "google"
    assert reg.resolve_provider_alias("यूट्यूब").provider_id == "youtube"
    assert reg.resolve_provider_alias("yt").provider_id == "youtube"
    assert len(reg.list_providers()) == 2


@pytest.mark.unit
def test_unknown_provider_and_bad_definition_rejected() -> None:
    reg = SearchProviderRegistry()
    with pytest.raises(SearchProviderError) as exc1:
        reg.get_provider("bing")
    assert exc1.value.error_code == "SEARCH_PROVIDER_NOT_FOUND"

    with pytest.raises(SearchProviderError):
        SearchProviderRegistry(default_provider_id="unknown")

    bad_scheme = SearchProvider(
        provider_id="evil",
        display_name="Evil",
        aliases=("evil",),
        scheme="javascript",
        canonical_host="example.com",
        search_path="/search",
        query_parameter_name="q",
        allowed_navigation_hosts=("example.com",),
    )
    with pytest.raises(SearchProviderError):
        validate_provider_definition(bad_scheme)


@pytest.mark.unit
def test_provider_enablement_overrides() -> None:
    reg = SearchProviderRegistry(enabled_overrides={"youtube": False})
    assert reg.get_provider("google").enabled is True
    assert reg.get_provider("youtube").enabled is False
