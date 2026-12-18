"""Tests for model-eligible tool policy, compact ToolCatalogBuilder, and CandidateSelector snapshots."""

from __future__ import annotations

from jarvis_lite.brain.planning.catalog_selector import CandidateSelector
from jarvis_lite.brain.planning.tool_catalog import (
    EXCLUDED_AI_CATEGORIES,
    ToolCatalogBuilder,
    is_tool_eligible_for_ai,
)
from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.config.paths import resolve_project_root
from jarvis_lite.tools.catalog import register_builtin_tools
from jarvis_lite.tools.registry import ToolRegistry


def test_compact_catalog_excludes_high_risk_categories_and_tools() -> None:
    root = resolve_project_root()
    cfg = ConfigurationManager(project_root=root).load().config
    treg = ToolRegistry()
    register_builtin_tools(treg, finalize=True)

    entries = ToolCatalogBuilder(treg, cfg).build_eligible_entries(only_operational=False)
    ids = {e.tool_id for e in entries}

    # Eligible examples present
    assert "apps.open" in ids
    assert "audio.set_volume" in ids
    assert "browser.search_youtube" in ids
    assert "workflows.run" in ids

    # Sensitive/excluded tools strictly hidden
    for forbidden in (
        "power.shutdown",
        "power.restart",
        "keyboard.press",
        "mouse.click",
        "text.type",
        "files.create_file",
        "files.rename_file",
        "files.replace_content",
        "windows.close",
    ):
        assert forbidden not in ids
        defn = treg.get(forbidden)
        assert defn is not None
        elig, _ = is_tool_eligible_for_ai(defn)
        assert elig is False

    assert EXCLUDED_AI_CATEGORIES


def test_candidate_selector_bounds_and_snapshot_binding() -> None:
    root = resolve_project_root()
    cfg = ConfigurationManager(project_root=root).load().config
    treg = ToolRegistry()
    register_builtin_tools(treg, finalize=True)
    selector = CandidateSelector(tool_registry=treg, config=cfg)

    cands_aud, snap_aud = selector.select_candidates(
        user_text="Awaaz thodi kam chahiye",
        request_id="req-aud-1",
    )
    assert 1 <= len(cands_aud) <= cfg.ai.planner.max_candidate_tools
    assert snap_aud.request_id == "req-aud-1"
    assert any(c.tool_id.startswith("audio.") for c in cands_aud)
    assert snap_aud.contains_tool("audio.decrease_volume")

    cands_app, snap_app = selector.select_candidates(
        user_text="Mujhe internet chalana hai",
        request_id="req-app-1",
    )
    assert any(c.tool_id == "apps.open" for c in cands_app)
    assert snap_app.catalog_hash != snap_aud.catalog_hash or snap_app.selected_tool_ids != snap_aud.selected_tool_ids
