"""Deterministic application alias and preferred-browser resolution."""

from __future__ import annotations

import difflib
from dataclasses import dataclass

from jarvis_lite.tools.application_registry.models import (
    ApplicationDefinition,
    ApplicationDiscoveryResult,
)
from jarvis_lite.tools.application_registry.registry import ApplicationRegistry

_GENERIC_BROWSER_ALIASES = frozenset({"browser", "web browser", "internet browser"})
_BROWSER_ID_MAP = {
    "chrome": "google_chrome",
    "google_chrome": "google_chrome",
    "edge": "microsoft_edge",
    "microsoft_edge": "microsoft_edge",
    "firefox": "mozilla_firefox",
    "mozilla_firefox": "mozilla_firefox",
    "brave": "brave",
}


@dataclass(frozen=True)
class ApplicationResolution:
    """Result of resolving a user-supplied application alias or ID."""

    found: bool
    definition: ApplicationDefinition | None = None
    discovery: ApplicationDiscoveryResult | None = None
    suggestions: tuple[str, ...] = ()
    error_code: str | None = None
    message: str = ""


class ApplicationResolver:
    """Resolves application identifiers/aliases safely without fuzzy auto-execution."""

    def __init__(
        self,
        registry: ApplicationRegistry,
        *,
        preferred_browser: str = "google_chrome",
    ) -> None:
        self._registry = registry
        self._preferred_browser = _BROWSER_ID_MAP.get(
            preferred_browser.strip().lower(), preferred_browser.strip().lower()
        )

    def resolve(
        self,
        alias_or_id: str,
        *,
        force_refresh: bool = False,
    ) -> ApplicationResolution:
        if not isinstance(alias_or_id, str) or not alias_or_id.strip():
            return ApplicationResolution(
                found=False,
                error_code="INVALID_APPLICATION_QUERY",
                message="Application name cannot be empty.",
            )

        cleaned = " ".join(alias_or_id.strip().lower().split())
        if len(cleaned) > 128:
            return ApplicationResolution(
                found=False,
                error_code="APPLICATION_QUERY_TOO_LONG",
                message="Application name is too long.",
            )

        # Generic browser alias resolution via configured preferred_browser
        if cleaned in _GENERIC_BROWSER_ALIASES:
            defn = self._registry.get(self._preferred_browser)
        else:
            defn = self._registry.get(cleaned) or self._registry.resolve_alias(cleaned)

        if defn is None:
            matches = difflib.get_close_matches(
                cleaned, self._registry.all_aliases(), n=3, cutoff=0.6
            )
            suggestions = tuple(dict.fromkeys(matches))
            hint = f' Did you mean "{suggestions[0]}"?' if suggestions else ""
            return ApplicationResolution(
                found=False,
                suggestions=suggestions,
                error_code="UNKNOWN_APPLICATION",
                message=f"Application '{alias_or_id.strip()}' is not in the supported registry.{hint}",
            )

        disc = self._registry.discover_one(defn.app_id, force_refresh=force_refresh)
        return ApplicationResolution(
            found=True,
            definition=defn,
            discovery=disc,
        )
