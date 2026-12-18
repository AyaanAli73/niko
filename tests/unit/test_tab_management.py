"""Unit tests for managed browser tab tracking, selection, ambiguity, caps, and close confirmation."""

from __future__ import annotations

from pathlib import Path

import pytest

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.tools.browser import BrowserToolService
from jarvis_lite.tools.browser_control.discovery import BrowserBackendInfo
from jarvis_lite.tools.browser_control.tabs.errors import TabAmbiguousError
from jarvis_lite.tools.browser_control.tabs.models import (
    BrowserTabInfo,
    TabLifecycleState,
    TabOperationStatus,
)
from jarvis_lite.tools.browser_control.tabs.tab_selector import resolve_tab_target
from tests.fakes_browser_media import FakeMultiTabMediaBackend


def _make_svc(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    mgr = ConfigurationManager(project_root=Path(__file__).resolve().parents[2])
    mgr.load()
    monkeypatch.setattr(
        "jarvis_lite.tools.browser.select_managed_backend",
        lambda **_kw: (
            BrowserBackendInfo(
                browser_id="chrome",
                display_name="Google Chrome",
                channel="chrome",
                executable_path="C:/Chrome/chrome.exe",
                available=True,
                managed_supported=True,
                discovery_source="test",
            ),
            None,
            None,
        ),
    )
    fake = FakeMultiTabMediaBackend()
    svc = BrowserToolService(
        project_root=tmp_path,
        config_manager=mgr,
        backend_factory=lambda: fake,
    )
    svc.launch(headless=True)
    return svc, fake


@pytest.mark.unit
def test_tab_selector_handles_ambiguity_and_stale_generation() -> None:
    tabs = (
        BrowserTabInfo(
            page_id="P1",
            index=1,
            url="https://www.youtube.com/results?search_query=a",
            title="Python Tutorial - YouTube",
            url_host="www.youtube.com",
            is_active=True,
            is_closed=False,
            lifecycle_state=TabLifecycleState.ACTIVE,
            navigation_generation=2,
        ),
        BrowserTabInfo(
            page_id="P2",
            index=2,
            url="https://www.youtube.com/watch?v=123",
            title="Python Music - YouTube",
            url_host="www.youtube.com",
            is_active=False,
            is_closed=False,
            lifecycle_state=TabLifecycleState.OPEN_INACTIVE,
            navigation_generation=1,
        ),
    )
    with pytest.raises(TabAmbiguousError):
        resolve_tab_target(tabs, host="www.youtube.com")

    picked = resolve_tab_target(tabs, title="Python Music - YouTube")
    assert picked.page_id == "P2"

    with pytest.raises(Exception) as ei:
        resolve_tab_target(tabs, index=2, expected_generation=99)
    assert ei.value.error_code == "TAB_STATE_STALE"


@pytest.mark.unit
def test_managed_tab_lifecycle_cap_confirmation_and_last_tab_protection(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    svc, _fake = _make_svc(tmp_path, monkeypatch)
    svc.navigate("https://google.com", auto_launch=False)

    # Cannot close the last remaining tab even when confirmed
    last_close = svc.close_tab(confirmed=True)
    assert last_close.status == TabOperationStatus.BLOCKED
    assert last_close.error_code == "TAB_OPERATION_DISABLED"

    # Open tabs up to max_managed_tabs = 4
    r2 = svc.new_tab(target="https://youtube.com")
    assert r2.status == TabOperationStatus.SUCCESS and r2.tab_count == 2
    r3 = svc.new_tab(target="https://wikipedia.org")
    assert r3.status == TabOperationStatus.SUCCESS and r3.tab_count == 3
    r4 = svc.new_tab(target="https://github.com")
    assert r4.status == TabOperationStatus.SUCCESS and r4.tab_count == 4

    # 5th tab rejected by resource cap
    r5 = svc.new_tab(target="https://example.org")
    assert r5.status == TabOperationStatus.BLOCKED
    assert r5.error_code == "TAB_LIMIT_REACHED"

    # Selection by index / host / next / previous + out of range
    assert svc.select_tab(index=99).error_code == "TAB_INDEX_OUT_OF_RANGE"
    sel1 = svc.select_tab(index=1)
    assert sel1.status == TabOperationStatus.SUCCESS and sel1.active_page_id == "P1"

    nxt = svc.next_tab()
    assert nxt.status == TabOperationStatus.SUCCESS and nxt.active_page_id == "P2"

    prv = svc.previous_tab()
    assert prv.status == TabOperationStatus.SUCCESS and prv.active_page_id == "P1"

    # Unconfirmed close prompts confirmation cleanly
    unconf = svc.close_tab(host="github.com", confirmed=False)
    assert unconf.status == TabOperationStatus.CONFIRMATION_REQUIRED
    assert unconf.requires_confirmation is True
    assert unconf.error_code == "TAB_CLOSE_REQUIRES_CONFIRMATION"

    # Confirmed close removes tab cleanly
    conf = svc.close_tab(host="github.com", confirmed=True)
    assert conf.status == TabOperationStatus.SUCCESS
    assert conf.closed_page_id == "P4"
    assert conf.tab_count == 3
    svc.close()
