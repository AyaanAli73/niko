"""Command routing tests for Part 3.1 EN/HI/Hinglish browser commands and future boundaries."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from jarvis_lite.commands.models import CommandResultStatus
from jarvis_lite.core.application import JarvisApplication
from jarvis_lite.tools.browser_control.models import (
    BrowserBackendType,
    BrowserLaunchResult,
    BrowserMode,
    BrowserNavigationResult,
    BrowserNavigationStatus,
    BrowserPageInfo,
    BrowserProfileMode,
    BrowserSession,
    BrowserSessionStatus,
    BrowserVerificationLevel,
)


def _mock_browser_service() -> MagicMock:
    svc = MagicMock()
    svc.is_playwright_ready.return_value = (True, None)
    svc.list_backends.return_value = []
    svc.status.return_value = BrowserSession(
        session_id="bsess_cmd",
        status=BrowserSessionStatus.RUNNING,
        backend=BrowserBackendType.CHROME_PLAYWRIGHT,
        channel="chrome",
        executable_path="C:/Chrome/chrome.exe",
        profile_mode=BrowserProfileMode.EPHEMERAL,
        profile_dir="data/browser/profiles/_ephemeral/test",
        ephemeral=True,
        headless=False,
        browser_pid=1010,
        started_at="2026-12-12T00:00:00+00:00",
        last_activity_at="2026-12-12T00:00:00+00:00",
        active_page_id="P1",
        page_count=1,
        current_url="https://www.youtube.com/",
        current_title="YouTube",
    )
    svc.launch.return_value = BrowserLaunchResult(
        status=BrowserNavigationStatus.SUCCESS,
        verification_level=BrowserVerificationLevel.VERIFIED,
        mode=BrowserMode.MANAGED,
        backend=BrowserBackendType.CHROME_PLAYWRIGHT,
        session_id="bsess_cmd",
        channel="chrome",
        executable_path="C:/Chrome/chrome.exe",
        profile_mode=BrowserProfileMode.EPHEMERAL,
        profile_dir="data/browser/profiles/_ephemeral/test",
        ephemeral=True,
        browser_pid=1010,
        message="Launched Chrome.",
    )
    svc.open_url.side_effect = lambda target, mode="managed", **kw: BrowserNavigationResult(
        status=(
            BrowserNavigationStatus.NAVIGATION_REQUESTED
            if mode == "default"
            else BrowserNavigationStatus.SUCCESS
        ),
        verification_level=(
            BrowserVerificationLevel.REQUESTED_ONLY
            if mode == "default"
            else BrowserVerificationLevel.VERIFIED
        ),
        mode=BrowserMode.NORMAL_DEFAULT if mode == "default" else BrowserMode.MANAGED,
        backend=(
            BrowserBackendType.WEBBROWSER_FALLBACK
            if mode == "default"
            else BrowserBackendType.CHROME_PLAYWRIGHT
        ),
        session_id=None if mode == "default" else "bsess_cmd",
        page_id=None if mode == "default" else "P1",
        requested_input=target,
        resolved_url=f"https://resolved/{target}",
        final_url=None if mode == "default" else f"https://resolved/{target}",
        page_title=None if mode == "default" else "Resolved",
        http_status=None if mode == "default" else 200,
        redirected=False,
        message=f"Opened {target} ({mode}).",
    )
    svc.get_current_url.return_value = "https://www.youtube.com/"
    svc.get_page_info.return_value = BrowserPageInfo(
        page_id="P1",
        url="https://www.youtube.com/",
        title="YouTube",
        http_status=200,
        is_closed=False,
        observed_at="2026-12-12T00:00:00+00:00",
    )
    return svc


@pytest.mark.unit
def test_browser_commands_route_and_preserve_app_and_future_boundaries(jarvis_app: JarvisApplication) -> None:
    fake_browser = _mock_browser_service()
    # Configure runtime flags + inject mock BrowserToolService
    jarvis_app.initialize(
        runtime_overrides={
            "automation": {"enabled": True, "browser_enabled": True},
            "browser": {"enabled": True},
        }
    )
    jarvis_app.command_service._services["browser"] = fake_browser

    r1 = jarvis_app.command_service.process_text("launch automation browser")
    assert r1.command_id == "browser.launch"
    assert r1.status == CommandResultStatus.SUCCESS

    r2 = jarvis_app.command_service.process_text("open chrome in automation mode")
    assert r2.command_id == "browser.launch"

    r3 = jarvis_app.command_service.process_text("open youtube")
    assert r3.command_id == "browser.open_url"
    assert r3.status == CommandResultStatus.SUCCESS

    r4 = jarvis_app.command_service.process_text("youtube kholo")
    assert r4.command_id == "browser.open_url"

    r5 = jarvis_app.command_service.process_text("open https://example.com normally")
    assert r5.command_id == "browser.open_url"
    assert r5.data["mode"] == "default"

    r6 = jarvis_app.command_service.process_text("open google.com")
    assert r6.command_id == "browser.open_url"

    r7 = jarvis_app.command_service.process_text("abhi kaunsa url khula hai")
    assert r7.command_id == "browser.current_url"
    assert r7.data["url"] == "https://www.youtube.com/"

    # Part 2.1 app launching for Chrome must stay apps.open
    r_app = jarvis_app.command_service.process_text("open chrome --dry-run")
    assert r_app.command_id == "apps.open"

    # Missing-query search prompt vs Part 3.3+ future DOM/playback stubs
    for missing_q in ("Search YouTube", "Search Google"):
        r_miss = jarvis_app.command_service.process_text(missing_q)
        assert r_miss.status == CommandResultStatus.INVALID_INPUT
        assert r_miss.error_code == "SEARCH_QUERY_MISSING"

    for stub_cmd in ("play a video", "open first YouTube search result"):
        r_stub = jarvis_app.command_service.process_text(stub_cmd)
        assert r_stub.status == CommandResultStatus.NOT_IMPLEMENTED

    # Negation & compound commands remain blocked
    for blocked_cmd in ("Do not open youtube", "youtube mat kholo", "open youtube and then close"):
        r_blk = jarvis_app.command_service.process_text(blocked_cmd)
        assert r_blk.status == CommandResultStatus.INVALID_INPUT
