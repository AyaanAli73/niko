"""Integration tests for Part 8.2 real Playwright local fixture, tools, CLI, & doctor."""

from __future__ import annotations

import http.server
import json
import socketserver
import threading
from pathlib import Path

import pytest

from jarvis_lite.commands.models import CommandResultStatus, InputSource
from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.core.application import JarvisApplication
from jarvis_lite.core.health import run_health_check
from jarvis_lite.tools.browser import BrowserToolService
from jarvis_lite.tools.browser_control.discovery import is_playwright_available
from jarvis_lite.tools.catalog import build_builtin_tool_definitions
from jarvis_lite.vision import BrowserObservationService
from jarvis_lite.vision.models import ObservationStatus


def test_browser_vision_tools_cli_and_doctor() -> None:
    tools = {t.tool_id: t for t in build_builtin_tool_definitions()}
    expected = {
        "vision.browser_status",
        "vision.browser_inspect_page",
        "vision.browser_list_headings",
        "vision.browser_list_controls",
        "vision.browser_list_links",
        "vision.browser_list_results",
        "vision.browser_inspect_element",
        "vision.browser_refresh_observation",
        "vision.browser_clear_observation",
    }
    assert expected.issubset(tools.keys())
    for tid in expected:
        assert tools[tid].risk_level.value == "READ_ONLY"

    root = Path(__file__).resolve().parents[1]
    app = JarvisApplication(project_root=root)
    app.initialize()
    try:
        res = app.command_service.process_text("Browser observation status", input_source=InputSource.CLI_INTERACTIVE)
        assert res.status == CommandResultStatus.SUCCESS
        assert res.command_id == "vision.browser.status"

        doc = run_health_check(project_root=root)
        comps = {c.identifier: c for c in doc.components}
        assert "browser_observation" in comps
        assert comps["browser_observation"].implemented is True
    finally:
        app.shutdown()


def test_real_playwright_local_fixture_observation_and_freshness() -> None:
    if not is_playwright_available():
        pytest.skip("Playwright not available in test environment.")

    root = Path(__file__).resolve().parents[1]
    fixture_dir = root / "tests" / "fixtures" / "browser_observation"

    class _QuietHandler(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=str(fixture_dir), **kwargs)

        def log_message(self, format, *args):
            pass

    srv = socketserver.TCPServer(("127.0.0.1", 0), _QuietHandler)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()

    cfg_mgr = ConfigurationManager(project_root=root)
    cfg_mgr.load(
        runtime_overrides={
            "browser": {"enabled": True},
            "screen": {"enabled": True, "browser": {"enabled": True}},
        }
    )
    b_svc = BrowserToolService(config_manager=cfg_mgr, allow_test_fixture_loopback=True)
    obs_svc = BrowserObservationService(config=cfg_mgr.get_config(), browser_service=b_svc)
    try:
        b_svc.launch(headless=True)
        b_svc.navigate(f"http://127.0.0.1:{port}/index.html")
        obs = obs_svc.observe_current_page(session_id="pw_test")
        assert obs.status in {ObservationStatus.OBSERVED, ObservationStatus.PARTIALLY_OBSERVED}
        assert obs.safe_title == "JARVIS Browser Observation Fixture"

        safe_json = json.dumps(obs.to_safe_dict())
        assert "SYNTHETIC_PWD_CANARY_802" not in safe_json
        assert "SYNTHETIC_HIDDEN_TOKEN_802" not in safe_json
        assert "SYNTHETIC_PRIVATE_EDITABLE_802" not in safe_json

        # Verify EN + HI headings discovered in order
        headings = [e for e in obs.elements if e.role.value == "HEADING"]
        assert len(headings) >= 2
        assert "JARVIS Local Observation Page" in headings[0].safe_name

        # Verify duplicate "Save" buttons marked ambiguous
        saves = [e for e in obs.elements if e.role.value == "BUTTON" and e.safe_name == "Save"]
        assert len(saves) == 2 and all(e.locator_descriptor.ambiguous for e in saves)

        # Verify dynamic replacement invalidates B-reference
        dyn = next(e for e in obs.elements if e.safe_identifier == "btn-dynamic")
        backend = b_svc._sessions._backend
        backend._run_on_worker(
            lambda: backend._require_active_page_worker(None)[1].evaluate("window.__replaceDynamicButton()"),
            timeout_seconds=3.0,
        )
        ok_dyn, st_dyn, _, _ = obs_svc.inspect_element(session_id="pw_test", element_reference=dyn.element_reference)
        assert ok_dyn is False and st_dyn == ObservationStatus.TARGET_CHANGED

        # Verify navigation invalidates old references
        obs2 = obs_svc.observe_current_page(session_id="pw_test")
        dyn2 = next(e for e in obs2.elements if e.safe_identifier == "btn-dynamic")
        b_svc.navigate(f"http://127.0.0.1:{port}/secondary.html")
        ok_nav, st_nav, _, _ = obs_svc.inspect_element(session_id="pw_test", element_reference=dyn2.element_reference)
        assert ok_nav is False and st_nav in {ObservationStatus.TARGET_CHANGED, ObservationStatus.ELEMENT_NOT_AVAILABLE}
    finally:
        obs_svc.shutdown()
        b_svc.close_owned_resources()
        srv.shutdown()
        srv.server_close()
