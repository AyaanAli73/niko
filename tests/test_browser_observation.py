"""Tests for Part 8.2 BrowserObservationService admission, restricted URLs, & CSS bounds."""

from __future__ import annotations

from pathlib import Path

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.vision.browser.bounds_validator import validate_viewport_bounds
from jarvis_lite.vision.browser.url_sanitizer import is_restricted_browser_url, sanitize_browser_url
from jarvis_lite.vision.browser_view import BrowserObservationService
from jarvis_lite.vision.models import ObservationStatus


def test_disabled_and_no_managed_browser_return_honest_statuses() -> None:
    root = Path(__file__).resolve().parents[1]
    cfg_off = ConfigurationManager(project_root=root).load().config
    svc_off = BrowserObservationService(config=cfg_off)
    res_off = svc_off.observe_current_page(session_id="s1")
    assert res_off.status == ObservationStatus.OBSERVATION_DISABLED

    cfg_on = ConfigurationManager(project_root=root).load(
        runtime_overrides={"screen": {"enabled": True, "browser": {"enabled": True}}}
    ).config
    svc_on = BrowserObservationService(config=cfg_on, browser_service=None)
    res_no_browser = svc_on.observe_current_page(session_id="s1")
    assert res_no_browser.status == ObservationStatus.TARGET_UNAVAILABLE


def test_restricted_urls_and_viewport_bounds_validation() -> None:
    for bad in ("chrome://settings", "edge://flags", "about:blank", "chrome-extension://abc/x.html", "file:///C:/secret.txt", "devtools://devtools"):
        restricted, _ = is_restricted_browser_url(bad)
        assert restricted is True

    s_url, origin = sanitize_browser_url("https://user:pass@example.com/search?q=secret_token#frag")
    assert "user" not in s_url and "pass" not in s_url and "secret_token" not in s_url and "frag" not in s_url
    assert origin == "https://example.com"

    b_ok = validate_viewport_bounds({"x": -20, "y": 10, "width": 100, "height": 40}, viewport_width=1280, viewport_height=720)
    assert b_ok is not None and b_ok.coordinate_space == "viewport_css_pixels" and b_ok.intersects_viewport is True
    assert validate_viewport_bounds({"x": 0, "y": 0, "width": 0, "height": 10}, viewport_width=1280, viewport_height=720) is None
    assert validate_viewport_bounds({"x": float("nan"), "y": 0, "width": 10, "height": 10}, viewport_width=1280, viewport_height=720) is None
