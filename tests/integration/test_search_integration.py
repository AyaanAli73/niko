"""Integration tests for search tools inside Unified ToolRegistry, ToolExecutor, Commands, and Health."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

import pytest

from jarvis_lite.commands.models import CommandResultStatus
from jarvis_lite.core.application import JarvisApplication
from jarvis_lite.core.health import run_health_check
from jarvis_lite.tools.browser_control.models import (
    BrowserBackendType,
    BrowserMode,
    BrowserNavigationResult,
    BrowserNavigationStatus,
    BrowserSession,
    BrowserSessionStatus,
    BrowserVerificationLevel,
)
from jarvis_lite.tools.catalog import register_builtin_tools
from jarvis_lite.tools.context import create_trusted_context
from jarvis_lite.tools.contracts import (
    ActionOutcome,
    ActionResultStatus,
    TrustedInputSource,
    parse_tool_request_json,
)
from jarvis_lite.tools.executor import ToolExecutor
from jarvis_lite.tools.registry import ToolRegistry
from jarvis_lite.tools.schema_export import export_catalog


@pytest.mark.integration
def test_search_tools_registered_and_reported_by_health(tmp_path: Path) -> None:
    reg = ToolRegistry()
    register_builtin_tools(reg, finalize=True)
    assert reg.validate_registry() == []

    for tid in (
        "browser.search_google",
        "browser.search_youtube",
        "browser.search",
        "browser.search_status",
        "browser.repeat_search",
        "browser.clear_search_context",
    ):
        assert reg.contains(tid)

    exported = export_catalog(reg)
    yt_desc = next(t for t in exported["tools"] if t["tool_id"] == "browser.search_youtube")
    assert yt_desc["arguments"]["properties"]["query"]["x-sensitive"] is True

    app = JarvisApplication(project_root=tmp_path)
    app.initialize()
    try:
        report = run_health_check(project_root=tmp_path, config_manager=app._config_manager)
        sc_comp = next((c for c in report.components if c.identifier == "search_tools"), None)
        assert sc_comp is not None
        assert sc_comp.implemented is True
        assert sc_comp.status == "DISABLED"
    finally:
        app.shutdown()


@pytest.mark.integration
def test_synthetic_ai_json_search_and_interactive_session_sequence(tmp_path: Path) -> None:
    app = JarvisApplication(project_root=tmp_path)
    snap = app.initialize(
        runtime_overrides={
            "automation": {"enabled": True, "browser_enabled": True},
            "browser": {"enabled": True, "allow_internet": True},
            "search": {"enabled": True},
        }
    )
    fake_browser = MagicMock()
    fake_browser.is_playwright_ready.return_value = (True, None)
    fake_browser.status.return_value = BrowserSession(
        session_id="bsess_int",
        status=BrowserSessionStatus.RUNNING,
        backend=BrowserBackendType.CHROME_PLAYWRIGHT,
        channel="chrome",
        executable_path="C:/Chrome/chrome.exe",
        profile_mode=None,
        profile_dir=None,
        ephemeral=True,
        headless=False,
        browser_pid=5555,
        started_at="2026-12-13T00:00:00+00:00",
        last_activity_at="2026-12-13T00:00:00+00:00",
        active_page_id="P1",
        page_count=1,
        current_url="about:blank",
        current_title="",
    )
    fake_browser.navigate.side_effect = lambda url, **kw: BrowserNavigationResult(
        status=BrowserNavigationStatus.SUCCESS,
        verification_level=BrowserVerificationLevel.VERIFIED,
        mode=BrowserMode.MANAGED,
        backend=BrowserBackendType.CHROME_PLAYWRIGHT,
        session_id="bsess_int",
        page_id="P1",
        requested_input=url,
        resolved_url=url,
        final_url=url,
        page_title="Search Results",
        http_status=200,
        redirected=False,
    )
    app.command_service._services["browser"] = fake_browser

    try:
        r_g = app.command_service.process_text("search Google for Python tutorial")
        assert r_g.status == CommandResultStatus.SUCCESS
        assert r_g.data["provider"] == "google"
        assert r_g.data["result_content_verified"] is False

        r_y = app.command_service.process_text("YouTube par Blender animation search karo")
        assert r_y.status == CommandResultStatus.SUCCESS
        assert r_y.data["provider"] == "youtube"

        r_last = app.command_service.process_text("last search")
        assert r_last.status == CommandResultStatus.SUCCESS
        assert "Blender animation" in r_last.message

        r_rep = app.command_service.process_text("repeat last search")
        assert r_rep.status == CommandResultStatus.SUCCESS
        assert r_rep.data["provider"] == "youtube"

        r_clr = app.command_service.process_text("clear search context")
        assert r_clr.status == CommandResultStatus.SUCCESS
        assert r_clr.data["cleared"] is True

        # Synthetic local-AI JSON ToolRequest execution
        ex = ToolExecutor(app.tool_registry)
        ctx = create_trusted_context(
            session_id="ai_sess",
            input_source=TrustedInputSource.LOCAL_AI,
            config_snapshot=snap,
            services=app.command_service._services,
        )
        ai_req = parse_tool_request_json(
            '{"schema_version": 1, "tool_id": "browser.search_google", "arguments": {"query": "C++ tutorial"}}'
        )
        ai_res = ex.execute(ai_req, ctx)
        assert ai_res.status == ActionResultStatus.OK
        assert ai_res.outcome == ActionOutcome.VERIFIED
        assert ai_res.verification["scope"] == "search_navigation_only"
    finally:
        app.shutdown()
