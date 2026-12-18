"""Smoke test for Part 8.2 browser DOM observation (synthetic & real Playwright local fixture)."""

from __future__ import annotations

import argparse
import http.server
import json
import socketserver
import threading
from pathlib import Path
from typing import Any

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.config.paths import resolve_project_root
from jarvis_lite.tools.browser import BrowserToolService
from jarvis_lite.vision import BrowserObservationService
from jarvis_lite.vision.browser import build_elements_from_raw, compute_document_identity
from jarvis_lite.vision.models import ObservationStatus


def _start_fixture_server(directory: Path):
    class _QuietHandler(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=str(directory), **kwargs)

        def log_message(self, format, *args):
            pass

    srv = socketserver.TCPServer(("127.0.0.1", 0), _QuietHandler)
    port = srv.server_address[1]
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    return srv, port


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Smoke test Part 8.2 browser observation.")
    parser.add_argument("--synthetic", action="store_true")
    parser.add_argument("--local-fixture", action="store_true")
    parser.add_argument("--real-browser", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    if not (args.synthetic or args.local_fixture or args.real_browser):
        args.synthetic = True

    root = resolve_project_root()
    cfg = ConfigurationManager(project_root=root).load(
        runtime_overrides={
            "browser": {"enabled": True},
            "screen": {"enabled": True, "browser": {"enabled": True}},
        }
    ).config
    results: dict[str, Any] = {}

    if args.synthetic:
        raw = {
            "title": "Synthetic Page",
            "url": "http://127.0.0.1:8000/index.html",
            "time_origin": "1234",
            "viewport_width": 1280,
            "viewport_height": 720,
            "visited_nodes": 10,
            "truncation_reasons": [],
            "elements": [
                {"token": "n1", "tag": "h1", "role": "heading", "raw_name": "Main Title", "name_source": "text", "heading_level": 1, "rect": {"x": 10, "y": 10, "width": 300, "height": 40}},
                {"token": "n2", "tag": "button", "role": "button", "raw_name": "Save Draft", "test_id": "btn-save", "name_source": "text", "rect": {"x": 10, "y": 60, "width": 100, "height": 32}},
                {"token": "n3", "tag": "input", "input_type": "password", "role": "textbox", "raw_name": "SYNTHETIC_SECRET", "rect": {"x": 10, "y": 100, "width": 120, "height": 28}},
            ],
        }
        els, red, trunc = build_elements_from_raw(
            raw,
            cfg=cfg.screen.browser,
            trusted_session_id="smoke",
            browser_session_id="bs1",
            page_id="p1",
            nav_generation=1,
            document_identity=compute_document_identity(raw),
            observation_id="obs1",
            expires_at="2099-01-01T00:00:00+00:00",
        )
        blob = json.dumps([e.to_safe_dict() for e in els])
        results["synthetic"] = {
            "retained": len(els),
            "redacted": red,
            "canary_leaked": "SYNTHETIC_SECRET" in blob,
            "trunc": list(trunc),
        }

    if args.local_fixture or args.real_browser:
        fixture_dir = root / "tests" / "fixtures" / "browser_observation"
        srv, port = _start_fixture_server(fixture_dir)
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
            obs = obs_svc.observe_current_page(session_id="smoke_real")
            safe_json = json.dumps(obs.to_safe_dict())
            save_dups = [e for e in obs.elements if e.safe_name == "Save" and e.role.value == "BUTTON"]
            results["local_fixture"] = {
                "status": obs.status.value,
                "safe_title": obs.safe_title,
                "retained": obs.retained_element_count,
                "redacted": obs.redacted_element_count,
                "duplicate_save_ambiguous": all(e.locator_descriptor.ambiguous for e in save_dups) and len(save_dups) == 2,
                "pwd_canary_leaked": "SYNTHETIC_PWD_CANARY_802" in safe_json,
                "hidden_canary_leaked": "SYNTHETIC_HIDDEN_TOKEN_802" in safe_json,
                "editable_canary_leaked": "SYNTHETIC_PRIVATE_EDITABLE_802" in safe_json,
            }

            # Dynamic replacement check
            dyn = next((e for e in obs.elements if e.safe_identifier == "btn-dynamic"), None)
            if dyn is not None:
                backend = b_svc._sessions._backend
                backend._run_on_worker(lambda: backend._require_active_page_worker(None)[1].evaluate("window.__replaceDynamicButton()"), timeout_seconds=3.0)
                ok_dyn, st_dyn, _, _ = obs_svc.inspect_element(session_id="smoke_real", element_reference=dyn.element_reference)
                results["local_fixture"]["dynamic_replacement_rejected"] = (not ok_dyn and st_dyn == ObservationStatus.TARGET_CHANGED)
        finally:
            obs_svc.shutdown()
            b_svc.close_owned_resources()
            srv.shutdown()
            srv.server_close()

    print(json.dumps(results, indent=2) if args.json else f"Browser Observation Smoke: {results}")
    return 0


if __name__ == "__main__":
    import sys

    sys.exit(main())
