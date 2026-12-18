"""Unit tests for managed browser back/forward/reload history navigation."""

from __future__ import annotations

from pathlib import Path

import pytest

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.tools.browser import BrowserToolService
from jarvis_lite.tools.browser_control.discovery import BrowserBackendInfo
from jarvis_lite.tools.browser_control.models import BrowserVerificationLevel
from jarvis_lite.tools.browser_control.tabs.models import HistoryDirection, TabOperationStatus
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
def test_history_back_forward_reload_and_boundaries(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    svc, fake = _make_svc(tmp_path, monkeypatch)

    # Cannot go back/forward before navigation history exists
    b0 = svc.back()
    assert b0.status == TabOperationStatus.FAILED
    assert b0.error_code == "HISTORY_CANNOT_GO_BACK"
    assert b0.navigated is False

    svc.navigate("https://google.com", auto_launch=False)
    svc.navigate("https://youtube.com", auto_launch=False)

    f0 = svc.forward()
    assert f0.status == TabOperationStatus.FAILED
    assert f0.error_code == "HISTORY_CANNOT_GO_FORWARD"

    back = svc.back()
    assert back.status == TabOperationStatus.SUCCESS
    assert back.verification_level == BrowserVerificationLevel.VERIFIED
    assert back.direction == HistoryDirection.BACK
    assert "google.com" in (back.current_url or "")
    assert back.current_generation > back.previous_generation

    fwd = svc.forward()
    assert fwd.status == TabOperationStatus.SUCCESS
    assert "youtube.com" in (fwd.current_url or "")

    rel = svc.reload()
    assert rel.status == TabOperationStatus.SUCCESS
    assert rel.direction == HistoryDirection.RELOAD
    assert rel.current_generation > rel.previous_generation

    # Redirect block during history navigation is enforced fail-closed
    fake.block_next_history_redirect = True
    blk = svc.back()
    assert blk.status == TabOperationStatus.BLOCKED
    assert blk.error_code == "HISTORY_REDIRECT_BLOCKED"
    svc.close()
