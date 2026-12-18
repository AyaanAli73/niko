"""Unit tests for managed browser navigation, HTTP errors, redirects, and cancellation."""

from __future__ import annotations

import threading
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.tools.browser import BrowserToolService
from jarvis_lite.tools.browser_control import discovery
from jarvis_lite.tools.browser_control.backend import (
    BackendLaunchOutput,
    BackendNavigationOutput,
)
from jarvis_lite.tools.browser_control.errors import (
    BrowserBlockedTargetError,
    BrowserNavigationError,
)
from jarvis_lite.tools.browser_control.models import (
    BrowserBackendInfo,
    BrowserBackendType,
    BrowserNavigationStatus,
    BrowserPageInfo,
    BrowserVerificationLevel,
)


def _make_cfg(tmp_path: Path, **browser_overrides) -> ConfigurationManager:
    mgr = ConfigurationManager(project_root=tmp_path)
    mgr.load(
        runtime_overrides={
            "automation": {"enabled": True, "browser_enabled": True},
            "browser": {"enabled": True, **browser_overrides},
        }
    )
    return mgr


def _fake_backend_factory(nav_side_effect=None, http_status: int = 200, final_url: str = "https://www.youtube.com/"):
    mock_backend = MagicMock()
    mock_backend.is_connected.return_value = True
    mock_backend.close.return_value = (True, [])
    mock_backend.launch.return_value = BackendLaunchOutput(
        session_id="bsess_test",
        backend_type=BrowserBackendType.CHROME_PLAYWRIGHT,
        channel="chrome",
        executable_path="C:/Chrome/chrome.exe",
        browser_pid=9999,
        page_id="P1",
        current_url="about:blank",
        current_title="",
    )
    if nav_side_effect is not None:
        mock_backend.navigate.side_effect = nav_side_effect
    else:
        mock_backend.navigate.return_value = BackendNavigationOutput(
            page_id="P1",
            resolved_url="https://www.youtube.com/",
            final_url=final_url,
            page_title="YouTube",
            http_status=http_status,
            redirected=False,
        )
    mock_backend.get_page_info.return_value = BrowserPageInfo(
        page_id="P1",
        url=final_url,
        title="YouTube",
        http_status=http_status,
        is_closed=False,
        observed_at="2026-12-12T00:00:00+00:00",
    )
    return mock_backend


@pytest.mark.unit
def test_navigate_autolaunches_verifies_url_and_title(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    binfo = BrowserBackendInfo("google_chrome", "Google Chrome", "chrome", "C:/Chrome/chrome.exe", True, True, "mock")
    monkeypatch.setattr(discovery, "is_playwright_available", lambda: (True, None))
    monkeypatch.setattr("jarvis_lite.tools.browser.select_managed_backend", lambda **kw: (binfo, None, None))
    backend = _fake_backend_factory()

    svc = BrowserToolService(
        project_root=tmp_path,
        config_manager=_make_cfg(tmp_path),
        backend_factory=lambda: backend,
    )
    res = svc.navigate("youtube")
    assert res.status == BrowserNavigationStatus.SUCCESS
    assert res.verification_level == BrowserVerificationLevel.VERIFIED
    assert res.resolved_url == "https://www.youtube.com/"
    assert res.page_title == "YouTube"
    assert res.http_status == 200
    svc.close()


@pytest.mark.unit
def test_navigate_http_error_reported_accurately(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    binfo = BrowserBackendInfo("google_chrome", "Google Chrome", "chrome", "C:/Chrome/chrome.exe", True, True, "mock")
    monkeypatch.setattr("jarvis_lite.tools.browser.select_managed_backend", lambda **kw: (binfo, None, None))
    backend = _fake_backend_factory(http_status=404, final_url="https://example.com/missing")

    svc = BrowserToolService(
        project_root=tmp_path,
        config_manager=_make_cfg(tmp_path),
        backend_factory=lambda: backend,
    )
    res = svc.navigate("https://example.com/missing")
    assert res.status == BrowserNavigationStatus.HTTP_ERROR
    assert res.error_code == "BROWSER_HTTP_ERROR"
    assert res.http_status == 404
    svc.close()


@pytest.mark.unit
def test_navigate_timeout_and_redirect_block_and_cancel(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    binfo = BrowserBackendInfo("google_chrome", "Google Chrome", "chrome", "C:/Chrome/chrome.exe", True, True, "mock")
    monkeypatch.setattr("jarvis_lite.tools.browser.select_managed_backend", lambda **kw: (binfo, None, None))

    # Pre-cancelled token
    svc = BrowserToolService(
        project_root=tmp_path,
        config_manager=_make_cfg(tmp_path),
        backend_factory=lambda: _fake_backend_factory(),
    )
    tok = threading.Event()
    tok.set()
    cancel_res = svc.navigate("https://example.com", cancellation_token=tok)
    assert cancel_res.status == BrowserNavigationStatus.CANCELLED
    assert cancel_res.error_code == "BROWSER_CANCELLED"

    # Timeout
    svc_to = BrowserToolService(
        project_root=tmp_path,
        config_manager=_make_cfg(tmp_path),
        backend_factory=lambda: _fake_backend_factory(
            nav_side_effect=BrowserNavigationError("timed out", error_code="BROWSER_NAVIGATION_TIMEOUT")
        ),
    )
    to_res = svc_to.navigate("https://example.com")
    assert to_res.status == BrowserNavigationStatus.TIMEOUT
    assert to_res.error_code == "BROWSER_NAVIGATION_TIMEOUT"
    svc_to.close()

    # Blocked redirect
    svc_rd = BrowserToolService(
        project_root=tmp_path,
        config_manager=_make_cfg(tmp_path),
        backend_factory=lambda: _fake_backend_factory(
            nav_side_effect=BrowserBlockedTargetError("bad redirect", error_code="BROWSER_REDIRECT_BLOCKED")
        ),
    )
    rd_res = svc_rd.navigate("https://example.com")
    assert rd_res.status == BrowserNavigationStatus.BLOCKED
    assert rd_res.error_code == "BROWSER_REDIRECT_BLOCKED"
    svc_rd.close()
