"""Unit tests for BrowserSessionManager lifecycle states and external disconnect detection."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from jarvis_lite.tools.browser_control.backend import BackendLaunchOutput
from jarvis_lite.tools.browser_control.models import (
    BrowserBackendType,
    BrowserProfileMode,
    BrowserProfileSpec,
    BrowserSessionStatus,
)
from jarvis_lite.tools.browser_control.session_manager import BrowserSessionManager


@pytest.mark.unit
def test_session_lifecycle_transitions_and_disconnect() -> None:
    mgr = BrowserSessionManager()
    assert mgr.get_snapshot().status == BrowserSessionStatus.NOT_STARTED

    mgr.begin_starting()
    assert mgr.get_snapshot().status == BrowserSessionStatus.STARTING

    fake_backend = MagicMock()
    fake_backend.is_connected.return_value = True

    pspec = BrowserProfileSpec(
        mode=BrowserProfileMode.EPHEMERAL,
        browser_id="google_chrome",
        profile_dir="data/browser/profiles/test",
        ephemeral=True,
        owned_by_jarvis=True,
        created=True,
    )
    out = BackendLaunchOutput(
        session_id="bsess_abc123",
        backend_type=BrowserBackendType.CHROME_PLAYWRIGHT,
        channel="chrome",
        executable_path="C:/Chrome/chrome.exe",
        browser_pid=12345,
        page_id="P1",
        current_url="about:blank",
        current_title="",
    )
    snap = mgr.register_running(
        backend=fake_backend,
        launch_output=out,
        profile_spec=pspec,
        headless=False,
    )
    assert snap.status == BrowserSessionStatus.RUNNING
    assert snap.session_id == "bsess_abc123"
    assert snap.page_count == 1
    assert mgr.check_liveness() is True

    mgr.update_page_state(page_id="P1", url="https://example.com/", title="Example Domain")
    snap2 = mgr.get_snapshot()
    assert snap2.current_url == "https://example.com/"
    assert snap2.current_title == "Example Domain"

    fake_backend.is_connected.return_value = False
    assert mgr.check_liveness() is False
    assert mgr.get_snapshot().status == BrowserSessionStatus.DISCONNECTED

    _, _, sid = mgr.mark_closing()
    assert sid == "bsess_abc123"
    assert mgr.get_snapshot().status == BrowserSessionStatus.CLOSING
    mgr.finish_closed()
    assert mgr.get_snapshot().status == BrowserSessionStatus.CLOSED
