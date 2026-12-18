"""Fixed trusted catalog and registry of supported web search providers (Part 3.2)."""

from __future__ import annotations

from urllib.parse import urlparse

from jarvis_lite.tools.browser_control.search.errors import SearchProviderError
from jarvis_lite.tools.browser_control.search.models import SearchProvider

GOOGLE_PROVIDER = SearchProvider(
    provider_id="google",
    display_name="Google",
    aliases=("google", "google search", "गूगल"),
    scheme="https",
    canonical_host="www.google.com",
    search_path="/search",
    query_parameter_name="q",
    allowed_navigation_hosts=("www.google.com", "google.com"),
    enabled=True,
    supported_browser_modes=("managed", "default"),
    verification_policy="search_destination_and_query_readback",
)

YOUTUBE_PROVIDER = SearchProvider(
    provider_id="youtube",
    display_name="YouTube",
    aliases=("youtube", "yt", "youtube search", "यूट्यूब"),
    scheme="https",
    canonical_host="www.youtube.com",
    search_path="/results",
    query_parameter_name="search_query",
    allowed_navigation_hosts=("www.youtube.com",),
    enabled=True,
    supported_browser_modes=("managed", "default"),
    verification_policy="search_destination_and_query_readback",
)

BUILTIN_PROVIDERS: tuple[SearchProvider, ...] = (GOOGLE_PROVIDER, YOUTUBE_PROVIDER)


def validate_provider_definition(provider: SearchProvider, *, allow_local_test_http: bool = False) -> None:
    """Validate structural and security invariants on a SearchProvider definition."""
    if not provider.provider_id or not provider.provider_id.replace("_", "").isalnum():
        raise SearchProviderError(
            f"Invalid search provider_id '{provider.provider_id}'.",
            error_code="SEARCH_PROVIDER_NOT_FOUND",
        )
    allowed_schemes = {"https", "http"} if allow_local_test_http else {"https"}
    if provider.scheme.lower() not in allowed_schemes:
        raise SearchProviderError(
            f"Provider '{provider.provider_id}' uses forbidden scheme '{provider.scheme}'.",
            error_code="SEARCH_URL_INVALID",
        )
    if not provider.canonical_host or " " in provider.canonical_host or "@" in provider.canonical_host:
        raise SearchProviderError(
            f"Provider '{provider.provider_id}' has invalid canonical_host '{provider.canonical_host}'.",
            error_code="SEARCH_URL_INVALID",
        )
    parsed = urlparse(f"{provider.scheme}://{provider.canonical_host}{provider.search_path}")
    if not parsed.netloc or not provider.search_path.startswith("/"):
        raise SearchProviderError(
            f"Provider '{provider.provider_id}' has invalid search_path '{provider.search_path}'.",
            error_code="SEARCH_URL_INVALID",
        )
    if not provider.query_parameter_name or any(ch in provider.query_parameter_name for ch in "?&=#/ "):
        raise SearchProviderError(
            f"Provider '{provider.provider_id}' has invalid query parameter '{provider.query_parameter_name}'.",
            error_code="SEARCH_URL_INVALID",
        )
    if not provider.allowed_navigation_hosts:
        raise SearchProviderError(
            f"Provider '{provider.provider_id}' must declare non-empty allowed_navigation_hosts.",
            error_code="SEARCH_URL_INVALID",
        )


class SearchProviderRegistry:
    """Immutable-by-default deterministic search provider catalog."""

    def __init__(
        self,
        *,
        default_provider_id: str = "google",
        enabled_overrides: dict[str, bool] | None = None,
    ) -> None:
        self._providers: dict[str, SearchProvider] = {}
        self._alias_map: dict[str, str] = {}
        self._overrides = dict(enabled_overrides or {})
        self._default_provider_id = str(default_provider_id or "google").strip().lower()

        for prov in BUILTIN_PROVIDERS:
            validate_provider_definition(prov)
            self._register(prov)

        if self._default_provider_id not in self._providers:
            raise SearchProviderError(
                f"Configured default search provider '{default_provider_id}' is unknown.",
                error_code="SEARCH_PROVIDER_NOT_FOUND",
            )

    def _register(self, provider: SearchProvider, *, allow_local_test_http: bool = False) -> None:
        validate_provider_definition(provider, allow_local_test_http=allow_local_test_http)
        pid = provider.provider_id.lower()
        if pid in self._providers:
            raise SearchProviderError(
                f"Duplicate search provider identifier '{pid}'.",
                error_code="SEARCH_PROVIDER_NOT_FOUND",
            )
        if pid in self._overrides:
            enabled_val = bool(self._overrides[pid])
            provider = SearchProvider(
                provider_id=provider.provider_id,
                display_name=provider.display_name,
                aliases=provider.aliases,
                scheme=provider.scheme,
                canonical_host=provider.canonical_host,
                search_path=provider.search_path,
                query_parameter_name=provider.query_parameter_name,
                allowed_navigation_hosts=provider.allowed_navigation_hosts,
                enabled=enabled_val,
                supported_browser_modes=provider.supported_browser_modes,
                verification_policy=provider.verification_policy,
            )

        for raw_alias in (pid, *provider.aliases):
            key = " ".join(raw_alias.strip().lower().split())
            if key in self._alias_map and self._alias_map[key] != pid:
                raise SearchProviderError(
                    f"Ambiguous search provider alias '{key}' mapped to multiple providers.",
                    error_code="SEARCH_PROVIDER_NOT_FOUND",
                )
            self._alias_map[key] = pid
        self._providers[pid] = provider

    def register_test_provider(self, provider: SearchProvider) -> None:
        """Strictly scoped helper allowing isolated offline loopback fixtures without modifying production catalog."""
        pid = provider.provider_id.lower()
        # Allow explicit replacement only in dedicated test registries bound to 127.0.0.1
        if not provider.canonical_host.startswith("127.0.0.1"):
            raise SearchProviderError(
                "Test search provider must bind exclusively to 127.0.0.1.",
                error_code="SEARCH_URL_INVALID",
            )
        validate_provider_definition(provider, allow_local_test_http=True)
        self._providers[pid] = provider
        self._alias_map[pid] = pid
        for a in provider.aliases:
            self._alias_map[" ".join(a.strip().lower().split())] = pid

    def get_provider(self, provider_id: str) -> SearchProvider:
        if not isinstance(provider_id, str) or not provider_id.strip():
            raise SearchProviderError(
                "Search provider identifier cannot be empty.",
                error_code="SEARCH_PROVIDER_NOT_FOUND",
            )
        key = provider_id.strip().lower()
        prov = self._providers.get(key)
        if prov is None:
            raise SearchProviderError(
                f"Unknown search provider '{provider_id}'. Supported providers: {', '.join(sorted(self._providers))}.",
                error_code="SEARCH_PROVIDER_NOT_FOUND",
            )
        return prov

    def resolve_provider_alias(self, alias: str) -> SearchProvider:
        if not isinstance(alias, str) or not alias.strip():
            raise SearchProviderError(
                "Search provider alias cannot be empty.",
                error_code="SEARCH_PROVIDER_NOT_FOUND",
            )
        key = " ".join(alias.strip().lower().split())
        pid = self._alias_map.get(key)
        if pid is None:
            raise SearchProviderError(
                f"Unknown search provider '{alias}'. Supported providers: {', '.join(sorted(self._providers))}.",
                error_code="SEARCH_PROVIDER_NOT_FOUND",
            )
        return self._providers[pid]

    def list_providers(self) -> tuple[SearchProvider, ...]:
        return tuple(self._providers.values())

    def get_default_provider(self) -> SearchProvider:
        return self._providers[self._default_provider_id]
