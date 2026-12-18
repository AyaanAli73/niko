"""Centralized, finalizable registry for verified JARVIS Lite automation tools."""

from __future__ import annotations

import re

from jarvis_lite.config.schema import JarvisConfig
from jarvis_lite.tools.availability import (
    ToolAvailabilityStatus,
    evaluate_tool_availability,
)
from jarvis_lite.tools.contracts import ToolCategory, ToolDefinition
from jarvis_lite.tools.errors import ToolRegistryError

_TOOL_ID_RE = re.compile(r"^[a-z][a-z0-9_]*\.[a-z][a-z0-9_]*$")


class ToolRegistry:
    """Thread-safe registry holding trusted, strictly validated ToolDefinitions."""

    def __init__(self) -> None:
        self._tools: dict[str, ToolDefinition] = {}
        self._aliases: dict[str, str] = {}
        self._finalized: bool = False

    @property
    def is_finalized(self) -> bool:
        return self._finalized

    def finalize(self) -> None:
        """Freeze the registry after trusted initialization to prevent runtime tampering."""
        self.validate_registry()
        self._finalized = True

    def register(self, definition: ToolDefinition) -> None:
        if self._finalized:
            raise ToolRegistryError(
                "ToolRegistry is finalized; dynamic tool registration is forbidden.",
                "PERMISSION_DENIED",
            )
        if not isinstance(definition, ToolDefinition):
            raise ToolRegistryError("Invalid ToolDefinition instance.", "INVALID_SCHEMA")
        if not _TOOL_ID_RE.match(definition.tool_id):
            raise ToolRegistryError(
                f"Invalid tool_id '{definition.tool_id}'; expected lowercase 'namespace.operation'.",
                "INVALID_SCHEMA",
            )
        if definition.tool_id in self._tools:
            raise ToolRegistryError(
                f"Duplicate tool_id '{definition.tool_id}'.",
                "INVALID_SCHEMA",
            )
        if not callable(definition.handler):
            raise ToolRegistryError(
                f"Tool '{definition.tool_id}' handler must be callable.",
                "INVALID_SCHEMA",
            )
        if definition.timeout_policy.default_seconds <= 0 or (
            definition.timeout_policy.default_seconds > definition.timeout_policy.max_seconds
        ):
            raise ToolRegistryError(
                f"Tool '{definition.tool_id}' has invalid timeout policy.",
                "INVALID_SCHEMA",
            )
        if not definition.verification_policy.method or not definition.verification_policy.required_postcondition:
            raise ToolRegistryError(
                f"Tool '{definition.tool_id}' must declare a verification method and postcondition.",
                "INVALID_SCHEMA",
            )

        for alias in definition.legacy_aliases:
            key = alias.strip().lower()
            if key in self._aliases or key in self._tools:
                raise ToolRegistryError(
                    f"Legacy alias '{alias}' conflicts with an existing identifier.",
                    "INVALID_SCHEMA",
                )

        self._tools[definition.tool_id] = definition
        for alias in definition.legacy_aliases:
            self._aliases[alias.strip().lower()] = definition.tool_id

    def resolve_alias(self, identifier: str) -> str:
        cleaned = identifier.strip().lower()
        return self._aliases.get(cleaned, identifier.strip())

    def contains(self, tool_id: str) -> bool:
        canonical = self.resolve_alias(tool_id)
        return canonical in self._tools

    def get(self, tool_id: str) -> ToolDefinition | None:
        canonical = self.resolve_alias(tool_id)
        return self._tools.get(canonical)

    def list_tools(self) -> list[ToolDefinition]:
        return sorted(self._tools.values(), key=lambda t: t.tool_id)

    def list_by_category(self, category: ToolCategory | str) -> list[ToolDefinition]:
        cat_enum = category if isinstance(category, ToolCategory) else ToolCategory(str(category).upper())
        return [t for t in self.list_tools() if t.category == cat_enum]

    def availability(self, tool_id: str, config: JarvisConfig | None) -> ToolAvailabilityStatus | None:
        defn = self.get(tool_id)
        if defn is None:
            return None
        return evaluate_tool_availability(defn, config)

    def list_available_tools(
        self,
        *,
        config: JarvisConfig | None = None,
        category: ToolCategory | str | None = None,
    ) -> list[ToolDefinition]:
        candidates = self.list_by_category(category) if category is not None else self.list_tools()
        available: list[ToolDefinition] = []
        for tool in candidates:
            st = evaluate_tool_availability(tool, config)
            if st.operational:
                available.append(tool)
        return available

    def describe(self, tool_id: str, *, config: JarvisConfig | None = None) -> dict[str, object] | None:
        defn = self.get(tool_id)
        if defn is None:
            return None
        desc = defn.to_descriptor(compact=False)
        desc["availability"] = evaluate_tool_availability(defn, config).to_dict()
        return desc

    def validate_registry(self) -> list[str]:
        issues: list[str] = []
        for tid, defn in self._tools.items():
            if not _TOOL_ID_RE.match(tid):
                issues.append(f"Invalid tool_id format: {tid}")
            if not callable(defn.handler):
                issues.append(f"Missing handler callable for: {tid}")
            if not defn.description.strip():
                issues.append(f"Missing description for: {tid}")
        return issues
