"""Unit tests for BrowserToolService launch reuse, dry-run, internet gating, and webbrowser fallback."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

import pytest

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.tools.browser import BrowserToolService
from jarvis_lite.tools.browser_control.backend import BackendLaunchOutput
from jarvis_lite.tools.browser_control.models import (
    BrowserBackendInfo,
    BrowserBackendType,
    BrowserMode,
    BrowserNavigationStatus,
    BrowserSessionStatus,
    BrowserVerificationLevel,
)
from jarvis_lite.tools.browser_control.webbrowser_backend import WebBrowserFallbackBackend


@pytest.mark.unit
def test_launch_reuse_and_dry_run(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    binfo = BrowserBackendInfo("google_chrome", "Google Chrome", "chrome", "C:/Chrome/chrome.exe", True, True, "mock")
    monkeypatch.setattr("jarvis_lite.tools.browser.select_managed_backend", lambda **kw: (binfo, None, None))

    fake_backend = MagicMock()
    fake_backend.is_connected.return_value = True
    fake_backend.close.return_value = (True, [])
    fake_backend.launch.return_value = BackendLaunchOutput(
        session_id="bsess_1",
        backend_type=BrowserBackendType.CHROME_PLAYWRIGHT,
        channel="chrome",
        executable_path="C:/Chrome/chrome.exe",
        browser_pid=4242,
        page_id="P1",
        current_url="about:blank",
        current_title="",
    )
    fake_backend.get_page_info.return_value = MagicMock(page_id="P1", url="about:blank", title="")

    mgr = ConfigurationManager(project_root=tmp_path)
    mgr.load(
        runtime_overrides={
            "automation": {"enabled": True, "browser_enabled": True},
            "browser": {"enabled": True},
        }
    )
    svc = BrowserToolService(project_root=tmp_path, config_manager=mgr, backend_factory=lambda: fake_backend)

    dry = svc.launch(dry_run=True)
    assert dry.status == BrowserNavigationStatus.DRY_RUN
    fake_backend.launch.assert_not_called()

    first = svc.launch()
    assert first.status == BrowserNavigationStatus.SUCCESS
    assert first.reused_existing is False

    second = svc.launch()
    assert second.status == BrowserNavigationStatus.SUCCESS
    assert second.reused_existing is True
    assert fake_backend.launch.call_count == 1

    closed = svc.close()
    assert closed.status == BrowserNavigationStatus.SUCCESS
    assert svc.status().status == BrowserSessionStatus.CLOSED


@pytest.mark.unit
def test_webbrowser_fallback_is_explicitly_unverified(tmp_path: Path) -> None:
    opened_urls: list[str] = []
    wb = WebBrowserFallbackBackend(opener=lambda u: opened_urls.append(u) is None or True)
    mgr = ConfigurationManager(project_root=tmp_path)
    mgr.load(
        runtime_overrides={
            "automation": {"enabled": True, "browser_enabled": True},
            "browser": {"enabled": True},
        }
    )
    svc = BrowserToolService(project_root=tmp_path, config_manager=mgr, webbrowser_backend=wb)

    res = svc.open_url("https://example.com", mode="default")
    assert res.status == BrowserNavigationStatus.NAVIGATION_REQUESTED
    assert res.verification_level == BrowserVerificationLevel.REQUESTED_ONLY
    assert res.mode == BrowserMode.NORMAL_DEFAULT
    assert opened_urls == ["https://example.com/"]
    assert svc.status().status == BrowserSessionStatus.NOT_STARTED


@pytest.mark.unit
def test_internet_disabled_blocks_external_urls(tmp_path: Path) -> None:
    mgr = ConfigurationManager(project_root=tmp_path)
    mgr.load(
        runtime_overrides={
            "automation": {"enabled": True, "browser_enabled": True},
            "browser": {"enabled": True, "allow_internet": False},
        }
    )
    svc = BrowserToolService(project_root=tmp_path, config_manager=mgr)
    res = svc.open_url("youtube")
    assert res.status == BrowserNavigationStatus.BLOCKED
    assert res.error_code == "BROWSER_INTERNET_DISABLED"
