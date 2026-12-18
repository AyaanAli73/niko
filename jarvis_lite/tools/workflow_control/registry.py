"""Centralized WorkflowRegistry with duplicate guards, alias lookup, and capability inspection."""

from __future__ import annotations

from typing import Any

from jarvis_lite.config.schema import JarvisConfig
from jarvis_lite.tools.availability import evaluate_tool_availability
from jarvis_lite.tools.registry import ToolRegistry
from jarvis_lite.tools.workflow_control.errors import WorkflowControlError
from jarvis_lite.tools.workflow_control.models import WorkflowDefinition


class WorkflowRegistry:
    """Authoritative registry of reviewed declarative desktop workflows."""

    def __init__(
        self,
        *,
        tool_registry: ToolRegistry | None = None,
        max_workflows: int = 30,
    ) -> None:
        self._tool_registry = tool_registry
        self._max_workflows = max(1, int(max_workflows))
        self._definitions: dict[str, WorkflowDefinition] = {}
        self._aliases: dict[str, str] = {}

    def clear(self) -> None:
        self._definitions.clear()
        self._aliases.clear()

    def validate_definition(self, definition: WorkflowDefinition) -> list[str]:
        issues: list[str] = []
        if definition.workflow_id in self._definitions:
            issues.append(f"Duplicate workflow_id '{definition.workflow_id}'.")
        for al in definition.aliases:
            norm = al.strip().lower()
            if norm in self._aliases:
                issues.append(f"Duplicate workflow alias '{norm}'.")
        if self._tool_registry is not None:
            for st in definition.steps:
                if self._tool_registry.get(st.tool_id) is None:
                    issues.append(f"Step '{st.step_id}' references unknown tool '{st.tool_id}'.")
        return issues

    def register(self, definition: WorkflowDefinition) -> None:
        if len(self._definitions) >= self._max_workflows:
            raise WorkflowControlError(
                "WORKFLOW_DEFINITION_INVALID",
                f"Cannot register '{definition.workflow_id}': max_registered_workflows={self._max_workflows} reached.",
            )
        if definition.workflow_id in self._definitions:
            raise WorkflowControlError(
                "WORKFLOW_DEFINITION_INVALID",
                f"Duplicate workflow_id '{definition.workflow_id}'.",
            )
        norm_aliases: list[str] = []
        for al in definition.aliases:
            norm = al.strip().lower()
            if norm in self._aliases or norm in norm_aliases:
                raise WorkflowControlError(
                    "WORKFLOW_DEFINITION_INVALID",
                    f"Duplicate workflow alias '{norm}' for '{definition.workflow_id}'.",
                )
            norm_aliases.append(norm)
        if self._tool_registry is not None:
            for st in definition.steps:
                if self._tool_registry.get(st.tool_id) is None:
                    raise WorkflowControlError(
                        "WORKFLOW_TOOL_UNAVAILABLE",
                        f"Cannot register '{definition.workflow_id}': tool '{st.tool_id}' is not registered.",
                    )
        self._definitions[definition.workflow_id] = definition
        for norm in norm_aliases:
            self._aliases[norm] = definition.workflow_id

    def get(self, workflow_id: str) -> WorkflowDefinition | None:
        if not isinstance(workflow_id, str):
            return None
        return self._definitions.get(workflow_id.strip().lower())

    def resolve_alias(self, alias_or_id: str) -> WorkflowDefinition | None:
        if not isinstance(alias_or_id, str):
            return None
        norm = " ".join(alias_or_id.strip().lower().split())
        if norm in self._definitions:
            return self._definitions[norm]
        wid = self._aliases.get(norm)
        return self._definitions.get(wid) if wid else None

    def list_workflows(self) -> list[WorkflowDefinition]:
        return [self._definitions[k] for k in sorted(self._definitions)]

    def list_enabled(self) -> list[WorkflowDefinition]:
        return [d for d in self.list_workflows() if d.enabled]

    def get_capabilities(
        self,
        workflow_id: str,
        *,
        config: JarvisConfig | None = None,
        app_registry: Any = None,
    ) -> dict[str, Any]:
        """Inspect registration, enablement, tool readiness, and required apps without mutating."""
        defn = self.get(workflow_id)
        if defn is None:
            raise WorkflowControlError("WORKFLOW_NOT_FOUND", f"Unknown workflow '{workflow_id}'.")

        missing_tools: list[str] = []
        disabled_tools: list[str] = []
        required_perms: set[str] = set()
        missing_apps: list[str] = []
        notes: list[str] = []

        for st in defn.steps:
            t_def = self._tool_registry.get(st.tool_id) if self._tool_registry is not None else None
            if t_def is None:
                missing_tools.append(st.tool_id)
                continue
            for p in t_def.required_permissions:
                required_perms.add(p)
            avail = evaluate_tool_availability(t_def, config)
            if not avail.operational:
                disabled_tools.append(f"{st.tool_id}:{avail.error_code or avail.state_label}")
            if st.requires_app and app_registry is not None and st.required:
                disc = app_registry.discover_one(st.requires_app)
                if disc is None or disc.availability.value != "AVAILABLE":
                    missing_apps.append(st.requires_app)

        if config is not None and not config.workflows.enabled:
            notes.append("[workflows].enabled is false")

        wf_enabled = bool(defn.enabled and (config.workflows.enabled if config is not None else True))
        available_now = bool(wf_enabled and not missing_tools and not disabled_tools and not missing_apps)
        return {
            "workflow_id": defn.workflow_id,
            "version": defn.version,
            "display_name": defn.display_name,
            "category": defn.category.value,
            "registered": True,
            "enabled": wf_enabled,
            "available": available_now,
            "required_permissions": sorted(required_perms),
            "missing_tools": sorted(set(missing_tools)),
            "disabled_tools": sorted(set(disabled_tools)),
            "missing_applications": sorted(set(missing_apps)),
            "notes": notes,
        }

    def list_available(
        self,
        *,
        config: JarvisConfig | None = None,
        app_registry: Any = None,
    ) -> list[dict[str, Any]]:
        return [
            self.get_capabilities(d.workflow_id, config=config, app_registry=app_registry)
            for d in self.list_workflows()
        ]
