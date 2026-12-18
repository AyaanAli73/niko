"""Integration tests for browser tools inside Unified ToolRegistry, ToolExecutor, Health, and App Lifecycle."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

import pytest

from jarvis_lite.core.application import JarvisApplication
from jarvis_lite.core.health import run_health_check
from jarvis_lite.tools.browser_control.models import (
    BrowserBackendInfo,
    BrowserCloseResult,
    BrowserNavigationStatus,
    BrowserSession,
    BrowserSessionStatus,
)
from jarvis_lite.tools.catalog import register_builtin_tools
from jarvis_lite.tools.context import create_trusted_context
from jarvis_lite.tools.contracts import (
    ActionOutcome,
    ActionResultStatus,
    ToolRequest,
    TrustedInputSource,
)
from jarvis_lite.tools.executor import ToolExecutor
from jarvis_lite.tools.registry import ToolRegistry
from jarvis_lite.tools.schema_export import export_catalog


@pytest.mark.integration
def test_browser_tools_registered_with_clean_schemas_and_health(tmp_path: Path) -> None:
    reg = ToolRegistry()
    register_builtin_tools(reg, finalize=True)
    assert reg.validate_registry() == []

    for tid in (
        "browser.list_backends",
        "browser.status",
        "browser.launch",
        "browser.open_url",
        "browser.navigate",
        "browser.open_external_url",
        "browser.current_url",
        "browser.page_info",
        "browser.close",
    ):
        assert reg.contains(tid)

    exported = export_catalog(reg)
    assert any(t["tool_id"] == "browser.navigate" for t in exported["tools"])

    app = JarvisApplication(project_root=tmp_path)
    snap = app.initialize()
    try:
        report = run_health_check(project_root=tmp_path, config_manager=app._config_manager)
        br_comp = next((c for c in report.components if c.identifier == "browser_automation"), None)
        assert br_comp is not None
        assert br_comp.implemented is True
        assert br_comp.status == "DISABLED"  # defaults in empty tmp_path have browser.enabled=False
        assert snap.config.browser.use_dedicated_profile is True
    finally:
        app.shutdown()


@pytest.mark.integration
def test_tool_executor_runs_browser_tools_and_app_shutdown_closes_owned_browser(tmp_path: Path) -> None:
    app = JarvisApplication(project_root=tmp_path)
    app.initialize(
        runtime_overrides={
            "automation": {"enabled": True, "browser_enabled": True},
            "browser": {"enabled": True},
        }
    )
    fake_svc = MagicMock()
    fake_svc.list_backends.return_value = [
        BrowserBackendInfo("google_chrome", "Google Chrome", "chrome", "C:/Chrome/chrome.exe", True, True, "mock")
    ]
    fake_svc.is_playwright_ready.return_value = (True, None)
    fake_svc.status.return_value = BrowserSession(
        session_id=None,
        status=BrowserSessionStatus.NOT_STARTED,
        backend=None,
        channel=None,
        executable_path=None,
        profile_mode=None,
        profile_dir=None,
        ephemeral=True,
        headless=False,
        browser_pid=None,
        started_at=None,
        last_activity_at=None,
        active_page_id=None,
        page_count=0,
        current_url=None,
        current_title=None,
    )
    fake_svc.close.return_value = BrowserCloseResult(
        status=BrowserNavigationStatus.SUCCESS,
        closed_session_id="bsess_x",
        cleanup_state="COMPLETE",
        profile_removed=True,
        message="Closed.",
    )
    app.command_service._services["browser"] = fake_svc

    ex = ToolExecutor(app.tool_registry)
    ctx = create_trusted_context(
        session_id="test_sess",
        input_source=TrustedInputSource.INTERNAL_TEST,
        config_snapshot=app._config_manager.get_snapshot(),
        services=app.command_service._services,
    )
    r_bk = ex.execute(ToolRequest(request_id="req_1", tool_id="browser.list_backends", arguments={}), ctx)
    assert r_bk.status == ActionResultStatus.OK
    assert r_bk.outcome == ActionOutcome.VERIFIED

    r_cls = ex.execute(ToolRequest(request_id="req_2", tool_id="browser.close", arguments={}), ctx)
    assert r_cls.status == ActionResultStatus.OK

    app.shutdown()
    fake_svc.close_owned_resources.assert_called_once()
