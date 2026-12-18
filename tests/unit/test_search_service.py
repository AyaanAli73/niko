"""Unit tests for SearchToolService: managed reuse, normal mode, cancellation, dry-run, repeat, and errors."""

from __future__ import annotations

import threading
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.tools.browser import BrowserToolService
from jarvis_lite.tools.browser_control.models import (
    BrowserBackendType,
    BrowserLaunchResult,
    BrowserMode,
    BrowserNavigationResult,
    BrowserNavigationStatus,
    BrowserSession,
    BrowserSessionStatus,
    BrowserVerificationLevel,
)
from jarvis_lite.tools.browser_control.search.errors import SearchContextError
from jarvis_lite.tools.browser_control.search.models import SearchOutcome, SearchRequest
from jarvis_lite.tools.browser_control.search.search_service import SearchToolService


def _fast_cfg(tmp_path: Path, **search_overrides) -> ConfigurationManager:
    mgr = ConfigurationManager(
        project_root=tmp_path,
        profile_resolver=lambda *_a: ("balanced", "balanced", [], []),
    )
    mgr.load(
        runtime_overrides={
            "automation": {"enabled": True, "browser_enabled": True},
            "browser": {"enabled": True, "allow_internet": True},
            "search": {"enabled": True, **search_overrides},
        }
    )
    return mgr


def _mock_browser(final_url: str = "https://www.google.com/search?q=Python", http_status: int = 200) -> MagicMock:
    b = MagicMock(spec=BrowserToolService)
    b.is_playwright_ready.return_value = (True, None)
    b.status.return_value = BrowserSession(
        session_id="bsess_1",
        status=BrowserSessionStatus.RUNNING,
        backend=BrowserBackendType.CHROME_PLAYWRIGHT,
        channel="chrome",
        executable_path="C:/Chrome/chrome.exe",
        profile_mode=None,
        profile_dir=None,
        ephemeral=True,
        headless=False,
        browser_pid=1111,
        started_at="2026-12-13T00:00:00+00:00",
        last_activity_at="2026-12-13T00:00:00+00:00",
        active_page_id="P1",
        page_count=1,
        current_url="about:blank",
        current_title="",
    )
    b.launch.return_value = BrowserLaunchResult(
        status=BrowserNavigationStatus.SUCCESS,
        verification_level=BrowserVerificationLevel.VERIFIED,
        mode=BrowserMode.MANAGED,
        backend=BrowserBackendType.CHROME_PLAYWRIGHT,
        session_id="bsess_1",
        channel="chrome",
        executable_path="C:/Chrome/chrome.exe",
        profile_mode=None,
        profile_dir=None,
        ephemeral=True,
        browser_pid=1111,
    )
    b.navigate.return_value = BrowserNavigationResult(
        status=BrowserNavigationStatus.SUCCESS,
        verification_level=BrowserVerificationLevel.VERIFIED,
        mode=BrowserMode.MANAGED,
        backend=BrowserBackendType.CHROME_PLAYWRIGHT,
        session_id="bsess_1",
        page_id="P1",
        requested_input=final_url,
        resolved_url=final_url,
        final_url=final_url,
        page_title="Google Search",
        http_status=http_status,
        redirected=False,
    )
    b.open_external_url.return_value = BrowserNavigationResult(
        status=BrowserNavigationStatus.NAVIGATION_REQUESTED,
        verification_level=BrowserVerificationLevel.REQUESTED_ONLY,
        mode=BrowserMode.NORMAL_DEFAULT,
        backend=BrowserBackendType.WEBBROWSER_FALLBACK,
        session_id=None,
        page_id=None,
        requested_input=final_url,
        resolved_url=final_url,
        final_url=None,
        page_title=None,
        http_status=None,
        redirected=False,
    )
    return b


@pytest.mark.unit
def test_managed_search_verifies_destination_query_and_reuses_session(tmp_path: Path) -> None:
    cfg = _fast_cfg(tmp_path)
    mb = _mock_browser("https://www.google.com/search?q=Python")
    svc = SearchToolService(browser_service=mb, config_manager=cfg)

    res = svc.search_google("Python")
    assert res.outcome == SearchOutcome.SEARCH_NAVIGATION_VERIFIED
    assert res.navigation_verified is True
    assert res.query_verified is True
    assert res.result_content_verified is False
    assert res.browser_session_id == "bsess_1"
    mb.launch.assert_not_called()  # reused running session

    rep = svc.repeat_last_search()
    assert rep.outcome == SearchOutcome.SEARCH_NAVIGATION_VERIFIED
    assert mb.navigate.call_count == 2


@pytest.mark.unit
def test_dry_run_and_pre_cancellation_make_no_browser_calls(tmp_path: Path) -> None:
    cfg = _fast_cfg(tmp_path)
    mb = _mock_browser()
    svc = SearchToolService(browser_service=mb, config_manager=cfg)

    dry = svc.search_youtube("Blender animation", dry_run=True)
    assert dry.outcome == SearchOutcome.DRY_RUN_COMPLETED
    mb.navigate.assert_not_called()
    assert svc.get_session_state().last_verified_provider is None

    tok = threading.Event()
    tok.set()
    can = svc.search_google("Python", cancellation_token=tok)
    assert can.outcome == SearchOutcome.CANCELLED
    mb.navigate.assert_not_called()


@pytest.mark.unit
def test_default_browser_mode_unverified_and_repeat_empty_raises(tmp_path: Path) -> None:
    cfg = _fast_cfg(tmp_path)
    mb = _mock_browser()
    svc = SearchToolService(browser_service=mb, config_manager=cfg)

    with pytest.raises(SearchContextError):
        svc.repeat_last_search()

    ext = svc.search_youtube("C++ tutorial", browser_mode="default")
    assert ext.outcome == SearchOutcome.SEARCH_NAVIGATION_REQUESTED
    assert ext.navigation_verified is False
    assert ext.query_verified is False
    mb.open_external_url.assert_called_once()


@pytest.mark.unit
def test_timeout_disconnect_consent_and_rate_limit_classified(tmp_path: Path) -> None:
    cfg = _fast_cfg(tmp_path)
    mb = _mock_browser("https://consent.google.com/m?continue=x", http_status=200)
    svc = SearchToolService(browser_service=mb, config_manager=cfg)
    assert svc.search_google("Python").outcome == SearchOutcome.USER_ATTENTION_REQUIRED

    mb2 = _mock_browser("https://www.google.com/search?q=Python", http_status=429)
    svc2 = SearchToolService(browser_service=mb2, config_manager=cfg)
    r429 = svc2.search_google("Python")
    assert r429.outcome == SearchOutcome.HTTP_ERROR
    assert r429.error_code == "SEARCH_RATE_LIMITED"
    assert mb2.navigate.call_count == 1  # no automatic retry

    mb3 = _mock_browser()
    mb3.navigate.return_value = BrowserNavigationResult(
        status=BrowserNavigationStatus.TIMEOUT,
        verification_level=BrowserVerificationLevel.FAILED,
        mode=BrowserMode.MANAGED,
        backend=BrowserBackendType.CHROME_PLAYWRIGHT,
        session_id="bsess_1",
        page_id="P1",
        requested_input="x",
        resolved_url="x",
        final_url=None,
        page_title=None,
        http_status=None,
        redirected=False,
        error_code="BROWSER_NAVIGATION_TIMEOUT",
        message="timeout",
    )
    svc3 = SearchToolService(browser_service=mb3, config_manager=cfg)
    assert svc3.execute_search(SearchRequest("r", "google", "Python")).outcome == SearchOutcome.SEARCH_TIMEOUT
