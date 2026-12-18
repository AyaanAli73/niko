"""Unit tests for browser discovery and backend selection (no real browsers launched)."""

from __future__ import annotations

from dataclasses import replace
from unittest.mock import MagicMock

import pytest

from jarvis_lite.tools.application_registry.models import (
    ApplicationCategory,
    ApplicationDefinition,
    ApplicationDiscoveryResult,
    DiscoveryAvailability,
    LaunchMethod,
)
from jarvis_lite.tools.application_registry.resolver import ApplicationResolution
from jarvis_lite.tools.browser_control import discovery


def _mock_resolution(app_id: str, name: str, exe_path: str | None, found: bool) -> ApplicationResolution:
    defn = ApplicationDefinition(
        app_id=app_id,
        display_name=name,
        category=ApplicationCategory.BROWSER,
        aliases=(app_id,),
        expected_executable_names=(f"{app_id}.exe",),
        expected_process_names=(f"{app_id}.exe",),
    )
    disc = ApplicationDiscoveryResult(
        app_id=app_id,
        availability=DiscoveryAvailability.AVAILABLE if found else DiscoveryAvailability.NOT_FOUND,
        launch_method=LaunchMethod.DIRECT_EXECUTABLE if found else None,
        executable_path=exe_path,
        packaged_app_id=None,
        discovery_source="mock",
    )
    return ApplicationResolution(found=found, definition=defn, discovery=disc)


@pytest.mark.unit
def test_discover_prefers_chrome_over_edge(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    chrome_exe = tmp_path / "chrome.exe"
    edge_exe = tmp_path / "msedge.exe"
    chrome_exe.write_text("", encoding="utf-8")
    edge_exe.write_text("", encoding="utf-8")

    fake_reg = MagicMock()
    fake_reg.find.side_effect = lambda app_id: (
        _mock_resolution("google_chrome", "Google Chrome", str(chrome_exe), True)
        if app_id == "google_chrome"
        else _mock_resolution("microsoft_edge", "Microsoft Edge", str(edge_exe), True)
    )
    monkeypatch.setattr(discovery, "is_playwright_available", lambda: (True, None))

    backends = discovery.discover_browser_backends(
        preferred_browser="chrome",
        allow_edge_fallback=True,
        app_registry=fake_reg,
    )
    assert [b.browser_id for b in backends] == ["google_chrome", "microsoft_edge"]
    assert backends[0].channel == "chrome"
    assert backends[0].managed_supported is True

    selected, code, _ = discovery.select_managed_backend(
        preferred_browser="chrome",
        allow_edge_fallback=True,
        app_registry=fake_reg,
    )
    assert code is None
    assert selected is not None
    assert selected.channel == "chrome"


@pytest.mark.unit
def test_edge_fallback_when_chrome_missing(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    edge_exe = tmp_path / "msedge.exe"
    edge_exe.write_text("", encoding="utf-8")

    fake_reg = MagicMock()
    fake_reg.find.side_effect = lambda app_id: (
        _mock_resolution("google_chrome", "Google Chrome", None, False)
        if app_id == "google_chrome"
        else _mock_resolution("microsoft_edge", "Microsoft Edge", str(edge_exe), True)
    )
    monkeypatch.setattr(discovery, "is_playwright_available", lambda: (True, None))

    selected, code, _ = discovery.select_managed_backend(
        preferred_browser="chrome",
        allow_edge_fallback=True,
        app_registry=fake_reg,
    )
    assert code is None
    assert selected is not None
    assert selected.channel == "msedge"

    selected_no_fb, code2, _ = discovery.select_managed_backend(
        preferred_browser="chrome",
        allow_edge_fallback=False,
        app_registry=fake_reg,
    )
    assert selected_no_fb is None
    assert code2 == "BROWSER_NOT_FOUND"


@pytest.mark.unit
def test_missing_playwright_reported_cleanly(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(discovery, "is_playwright_available", lambda: (False, "Playwright missing"))
    selected, code, msg = discovery.select_managed_backend()
    assert selected is None
    assert code == "BROWSER_PLAYWRIGHT_MISSING"
    assert "Playwright" in (msg or "")


@pytest.mark.unit
def test_unsupported_channel_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(discovery, "is_playwright_available", lambda: (True, None))
    selected, code, _ = discovery.select_managed_backend(requested_browser="firefox")
    assert selected is None
    assert code == "BROWSER_UNSUPPORTED_CHANNEL"
    _unused = replace
