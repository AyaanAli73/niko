"""Opt-in real Windows Playwright Chrome/Edge isolated-browser smoke test."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.config.paths import resolve_project_root
from jarvis_lite.tools.browser import BrowserToolService
from jarvis_lite.tools.browser_control.models import (
    BrowserNavigationStatus,
    BrowserSessionStatus,
)
from tests.fixtures.browser.navigation_fixture import BrowserTestFixtureServer


@pytest.mark.windows_automation
@pytest.mark.browser_automation
def test_real_isolated_browser_offline_fixture_smoke() -> None:
    if os.environ.get("JARVIS_RUN_BROWSER_SMOKE") != "1":
        pytest.skip("Set JARVIS_RUN_BROWSER_SMOKE=1 to run real Chrome/Edge Playwright smoke tests.")

    root = resolve_project_root()
    mgr = ConfigurationManager(project_root=root)
    mgr.load(
        runtime_overrides={
            "automation": {"enabled": True, "browser_enabled": True},
            "browser": {"enabled": True},
        }
    )

    with BrowserTestFixtureServer() as srv:
        svc = BrowserToolService(
            project_root=root,
            config_manager=mgr,
            allow_test_fixture_loopback=True,
        )
        try:
            launch_res = svc.launch(headless=True)
            assert launch_res.status == BrowserNavigationStatus.SUCCESS
            profile_dir = launch_res.profile_dir
            assert profile_dir is not None and Path(profile_dir).is_dir()

            r_home = svc.navigate(f"{srv.base_url}/index.html")
            assert r_home.status == BrowserNavigationStatus.SUCCESS
            assert "JARVIS Offline Test Home" in (r_home.page_title or "")

            r_redir = svc.navigate(f"{srv.base_url}/redirect")
            assert r_redir.status == BrowserNavigationStatus.SUCCESS
            assert r_redir.redirected is True

            r_404 = svc.navigate(f"{srv.base_url}/not_found")
            assert r_404.status == BrowserNavigationStatus.HTTP_ERROR
            assert r_404.http_status == 404

            r_bad_redir = svc.navigate(f"{srv.base_url}/bad_redirect")
            assert r_bad_redir.status == BrowserNavigationStatus.BLOCKED
            assert r_bad_redir.error_code == "BROWSER_REDIRECT_BLOCKED"

            close_res = svc.close()
            assert close_res.status == BrowserNavigationStatus.SUCCESS
            assert svc.status().status == BrowserSessionStatus.CLOSED
            assert not Path(profile_dir).exists()
        finally:
            svc.close_owned_resources()
