"""Tests for machine-readable schema export without internal secrets or callables."""

from __future__ import annotations

import json

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.tools.catalog import register_builtin_tools
from jarvis_lite.tools.contracts import ToolCategory
from jarvis_lite.tools.registry import ToolRegistry
from jarvis_lite.tools.schema_export import export_catalog, export_tool_schema


def test_schema_export_full_filtered_and_compact_json_serializable() -> None:
    cfg = ConfigurationManager().load().config
    reg = ToolRegistry()
    register_builtin_tools(reg, finalize=True)

    audio_cat = export_catalog(reg, config=cfg, category=ToolCategory.AUDIO, only_available=True)
    assert audio_cat["count"] >= 7
    serialized = json.dumps(audio_cat)
    assert "function " not in serialized
    assert "handler" not in serialized

    compact = export_catalog(reg, config=cfg, only_available=True, compact=True)
    assert all(set(t.keys()) == {"tool_id", "category", "description", "arguments", "risk_level", "supports_dry_run"} for t in compact["tools"])

    one = export_tool_schema(reg, "audio.set_volume", config=cfg)
    assert one is not None
    assert one["arguments"]["required"] == ["percent"]
