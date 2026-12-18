"""Trusted model-eligible tool policy and compact catalog builder from frozen ToolRegistry."""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass
from typing import Any

from jarvis_lite.config.schema import JarvisConfig
from jarvis_lite.tools.availability import evaluate_tool_availability
from jarvis_lite.tools.contracts import ToolCategory, ToolDefinition, ToolRiskLevel
from jarvis_lite.tools.registry import ToolRegistry

# Explicit policy allowlist: only well-bounded local tools eligible for model proposals.
ELIGIBLE_AI_TOOL_IDS: frozenset[str] = frozenset(
    {
        "apps.open",
        "apps.status",
        "apps.list",
        "windows.focus",
        "windows.minimize",
        "windows.maximize",
        "windows.restore",
        "windows.list",
        "windows.active",
        "audio.get_volume",
        "audio.set_volume",
        "audio.increase_volume",
        "audio.decrease_volume",
        "audio.mute",
        "audio.unmute",
        "audio.get_mute",
        "browser.open_url",
        "browser.search_google",
        "browser.search_youtube",
        "browser.media_play",
        "browser.media_pause",
        "browser.media_resume",
        "browser.media_status",
        "browser.tabs_list",
        "browser.tabs_new",
        "browser.tabs_next",
        "browser.tabs_previous",
        "files.find",
        "files.find_latest",
        "files.list_roots",
        "documents.open",
        "documents.get_metadata",
        "documents.status",
        "workflows.run",
    }
)

# High-impact / sensitive categories excluded even if future tools are added there
EXCLUDED_AI_CATEGORIES: frozenset[ToolCategory] = frozenset(
    {
        ToolCategory.POWER,
        ToolCategory.KEYBOARD,
        ToolCategory.MOUSE,
        ToolCategory.TEXT,
        ToolCategory.DISPLAY,
    }
)

REVIEWED_AI_WORKFLOW_IDS: frozenset[str] = frozenset(
    {
        "coding_workspace",
        "python_project_setup",
        "web_project_setup",
        "study_workspace",
    }
)


@dataclass(frozen=True)
class CompactArgSpec:
    name: str
    field_type: str
    required: bool
    summary: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class CompactToolEntry:
    tool_id: str
    category: str
    short_description: str
    risk_level: str
    operational: bool
    arguments: tuple[CompactArgSpec, ...]
    required_arguments: tuple[str, ...]
    schema_version: int = 1

    def prompt_signature(self, *, concise: bool = False) -> str:
        args_txt: list[str] = []
        for a in self.arguments:
            opt = "" if a.required else "?"
            args_txt.append(f"{a.name}{opt}:{a.summary}")
        joined_args = ", ".join(args_txt)
        sig = f"{self.tool_id}({joined_args})"
        if concise:
            return sig
        return f"{sig} - {self.short_description}"

    def allowed_domain_summary(self) -> dict[str, Any]:
        return {
            "required": list(self.required_arguments),
            "args": {a.name: {"type": a.field_type, "required": a.required, "constraint": a.summary} for a in self.arguments},
        }

    def to_dict(self) -> dict[str, Any]:
        return {
            "tool_id": self.tool_id,
            "category": self.category,
            "short_description": self.short_description,
            "risk_level": self.risk_level,
            "operational": self.operational,
            "required_arguments": list(self.required_arguments),
            "arguments": [a.to_dict() for a in self.arguments],
            "schema_version": self.schema_version,
        }


def is_tool_eligible_for_ai(defn: ToolDefinition) -> tuple[bool, str | None]:
    """Evaluate strictly whether a ToolDefinition may ever be exposed to the local AI planner."""
    if defn.category in EXCLUDED_AI_CATEGORIES:
        return False, f"Category '{defn.category.value}' is excluded from AI planner exposure."
    if defn.risk_level == ToolRiskLevel.RESTRICTED:
        return False, "RESTRICTED risk tools are never exposed to the AI planner."
    if defn.tool_id not in ELIGIBLE_AI_TOOL_IDS:
        return False, f"Tool '{defn.tool_id}' is outside the model-eligible allowlist."
    return True, None


def _summarize_field(name: str, field_schema: Any) -> CompactArgSpec:
    parts: list[str] = [field_schema.field_type]
    if field_schema.min_value is not None or field_schema.max_value is not None:
        lo = field_schema.min_value if field_schema.min_value is not None else ""
        hi = field_schema.max_value if field_schema.max_value is not None else ""
        parts.append(f"{lo}..{hi}")
    if field_schema.enum_values:
        enum_preview = "/".join(str(v) for v in field_schema.enum_values[:5])
        parts.append(f"[{enum_preview}]")
    if name in {"alias", "window_id"}:
        parts.append("approved_app")
    return CompactArgSpec(
        name=name,
        field_type=field_schema.field_type,
        required=bool(field_schema.required),
        summary=" ".join(parts),
    )


def compute_policy_revision(config: JarvisConfig | None) -> str:
    """Hash policy-relevant flags so mid-session policy changes invalidate stale catalogs."""
    if config is None:
        return "no_config_v1"
    payload = {
        "eligible": sorted(ELIGIBLE_AI_TOOL_IDS),
        "automation_enabled": config.automation.enabled,
        "app_launch": config.automation.application_launch_enabled,
        "win_mgmt": config.automation.window_management_enabled,
        "sys_ctrl": config.automation.system_controls_enabled,
        "browser_ctrl": config.automation.browser_enabled,
        "files_enabled": config.files.enabled,
        "docs_enabled": config.documents.enabled,
        "workflows_enabled": config.workflows.enabled,
        "planner_mode": config.ai.planner.execution_mode,
        "model_preview_only": config.ai.model_preview_only,
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode("utf-8")).hexdigest()[:16]


class ToolCatalogBuilder:
    """Derives sanitized compact tool descriptors directly from the frozen ToolRegistry."""

    def __init__(self, tool_registry: ToolRegistry, config: JarvisConfig | None = None) -> None:
        self._registry = tool_registry
        self._config = config

    def build_eligible_entries(
        self,
        *,
        category: str | None = None,
        only_operational: bool = True,
    ) -> list[CompactToolEntry]:
        tools = (
            self._registry.list_by_category(category)
            if category
            else self._registry.list_tools()
        )
        entries: list[CompactToolEntry] = []
        for defn in tools:
            eligible, _ = is_tool_eligible_for_ai(defn)
            if not eligible:
                continue
            avail = evaluate_tool_availability(defn, self._config)
            if only_operational and not avail.operational:
                continue

            arg_specs = tuple(
                _summarize_field(prop.name, prop.schema)
                for prop in defn.input_schema.properties
            )
            req_args = tuple(a.name for a in arg_specs if a.required)
            desc = " ".join(defn.description.strip().split())
            if len(desc) > 96:
                desc = desc[:93].rstrip() + "..."
            entries.append(
                CompactToolEntry(
                    tool_id=defn.tool_id,
                    category=defn.category.value,
                    short_description=desc,
                    risk_level=defn.risk_level.value,
                    operational=avail.operational,
                    arguments=arg_specs,
                    required_arguments=req_args,
                )
            )
        return entries

    def inspect_catalog_summary(self, *, only_operational: bool = True) -> dict[str, Any]:
        entries = self.build_eligible_entries(only_operational=only_operational)
        all_tools = self._registry.list_tools()
        return {
            "total_registered_tools": len(all_tools),
            "eligible_count": len(entries),
            "excluded_count": len(all_tools) - len(entries),
            "policy_revision": compute_policy_revision(self._config),
            "excluded_categories": sorted(c.value for c in EXCLUDED_AI_CATEGORIES),
            "tools": [e.to_dict() for e in entries],
        }
