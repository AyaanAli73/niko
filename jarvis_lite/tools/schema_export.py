"""Machine-readable schema exporter without leaking callables, secrets, or tokens."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from jarvis_lite.config.schema import JarvisConfig
from jarvis_lite.tools.availability import evaluate_tool_availability
from jarvis_lite.tools.contracts import ToolCategory
from jarvis_lite.tools.registry import ToolRegistry


def export_tool_schema(
    registry: ToolRegistry,
    tool_id: str,
    *,
    config: JarvisConfig | None = None,
    compact: bool = False,
) -> dict[str, Any] | None:
    defn = registry.get(tool_id)
    if defn is None:
        return None
    data = defn.to_descriptor(compact=compact)
    if not compact:
        data["availability"] = evaluate_tool_availability(defn, config).to_dict()
    return data


def export_catalog(
    registry: ToolRegistry,
    *,
    config: JarvisConfig | None = None,
    category: ToolCategory | str | None = None,
    only_available: bool = False,
    compact: bool = False,
) -> dict[str, Any]:
    if only_available:
        tools = registry.list_available_tools(config=config, category=category)
    elif category is not None:
        tools = registry.list_by_category(category)
    else:
        tools = registry.list_tools()

    exported: list[dict[str, Any]] = []
    for t in tools:
        entry = t.to_descriptor(compact=compact)
        if not compact:
            entry["availability"] = evaluate_tool_availability(t, config).to_dict()
        exported.append(entry)

    return {
        "schema_version": 1,
        "count": len(exported),
        "compact": compact,
        "only_available": only_available,
        "category": (category.value if isinstance(category, ToolCategory) else str(category).upper())
        if category is not None
        else None,
        "tools": exported,
    }


def save_exported_schemas(payload: dict[str, Any], output_path: Path) -> Path:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    return output_path
