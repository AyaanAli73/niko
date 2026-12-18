"""Centralized application registry managing supported definitions and discovery."""

from __future__ import annotations

from jarvis_lite.tools.application_registry.catalog import get_builtin_catalog
from jarvis_lite.tools.application_registry.discovery import ApplicationDiscoverer
from jarvis_lite.tools.application_registry.errors import (
    AmbiguousApplicationAliasError,
    DuplicateApplicationError,
)
from jarvis_lite.tools.application_registry.models import (
    ApplicationCategory,
    ApplicationDefinition,
    ApplicationDiscoveryResult,
    DiscoveryAvailability,
)


class ApplicationRegistry:
    """Stores supported ApplicationDefinitions and resolves aliases deterministically."""

    def __init__(
        self,
        *,
        discoverer: ApplicationDiscoverer | None = None,
        load_builtin: bool = True,
    ) -> None:
        self._apps: dict[str, ApplicationDefinition] = {}
        self._aliases: dict[str, str] = {}
        self._discoverer = discoverer or ApplicationDiscoverer()
        if load_builtin:
            for defn in get_builtin_catalog():
                self.register(defn)

    def register(self, definition: ApplicationDefinition) -> None:
        aid = definition.app_id.strip().lower()
        if aid in self._apps:
            raise DuplicateApplicationError(f"Application '{aid}' is already registered.", "DUPLICATE_APP_ID")

        if aid in self._aliases:
            raise AmbiguousApplicationAliasError(
                f"Application ID '{aid}' conflicts with existing alias for '{self._aliases[aid]}'.",
                "AMBIGUOUS_ALIAS",
            )

        local_aliases: set[str] = set()
        for raw in definition.aliases:
            alias = " ".join(raw.strip().lower().split())
            if not alias or alias in local_aliases:
                continue
            local_aliases.add(alias)
            if alias in self._aliases and self._aliases[alias] != aid:
                raise AmbiguousApplicationAliasError(
                    f"Alias '{alias}' is already registered to '{self._aliases[alias]}'.",
                    "AMBIGUOUS_ALIAS",
                )
            if alias in self._apps and alias != aid:
                raise AmbiguousApplicationAliasError(
                    f"Alias '{alias}' conflicts with application ID '{alias}'.",
                    "AMBIGUOUS_ALIAS",
                )

        self._apps[aid] = definition
        self._aliases[aid] = aid
        for alias in local_aliases:
            self._aliases[alias] = aid

    def get(self, app_id: str) -> ApplicationDefinition | None:
        return self._apps.get(app_id.strip().lower())

    def resolve_alias(self, alias: str) -> ApplicationDefinition | None:
        key = " ".join(alias.strip().lower().split())
        aid = self._aliases.get(key)
        return self._apps.get(aid) if aid else None

    def list_applications(self) -> list[ApplicationDefinition]:
        return sorted(self._apps.values(), key=lambda a: (a.category.value, a.app_id))

    def list_by_category(self, category: ApplicationCategory) -> list[ApplicationDefinition]:
        return [a for a in self.list_applications() if a.category == category]

    def get_supported_applications(self) -> list[ApplicationDefinition]:
        return [a for a in self.list_applications() if a.enabled]

    def discover_one(
        self, app_id: str, *, force_refresh: bool = False
    ) -> ApplicationDiscoveryResult | None:
        defn = self.get(app_id)
        if defn is None:
            return None
        return self._discoverer.discover(defn, force_refresh=force_refresh)

    def get_available_applications(
        self, *, force_refresh: bool = False
    ) -> list[tuple[ApplicationDefinition, ApplicationDiscoveryResult]]:
        available: list[tuple[ApplicationDefinition, ApplicationDiscoveryResult]] = []
        for defn in self.list_applications():
            disc = self._discoverer.discover(defn, force_refresh=force_refresh)
            if disc.availability == DiscoveryAvailability.AVAILABLE:
                available.append((defn, disc))
        return available

    def refresh_discovery(self) -> dict[str, ApplicationDiscoveryResult]:
        self._discoverer.clear_cache()
        return {
            defn.app_id: self._discoverer.discover(defn, force_refresh=True)
            for defn in self.list_applications()
        }

    def all_aliases(self) -> list[str]:
        return sorted(self._aliases.keys(), key=lambda s: (-len(s), s))
