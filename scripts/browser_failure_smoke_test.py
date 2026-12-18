"""Opt-in real-Chrome offline smoke test for Part 3.5 failures, offline context, and Phase 03 checkpoints."""

from __future__ import annotations

import argparse
import json
from typing import Any

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.config.paths import resolve_project_root
from jarvis_lite.tools.browser import BrowserToolService
from jarvis_lite.tools.browser_control.models import (
    BrowserNavigationStatus,
    BrowserSessionStatus,
)
from scripts.browser_quality_gate import browser_source_revision_hash
from tests.fixtures.browser.failure_fixture_server import (
    FailureAndCheckpointFixtureServer,
)


def run_browser_failure_smoke(*, headless: bool = True) -> dict[str, Any]:
    root = resolve_project_root()
    mgr = ConfigurationManager(project_root=root)
    mgr.load()
    svc = BrowserToolService(
        project_root=root,
        config_manager=mgr,
        allow_test_fixture_loopback=True,
    )
    steps: dict[str, Any] = {}
    with FailureAndCheckpointFixtureServer() as srv:
        try:
            launch = svc.launch(headless=headless, profile_mode="ephemeral")
            steps["launch"] = launch.status.value
            assert launch.status == BrowserNavigationStatus.SUCCESS, launch.message

            # 1. Ordinary success
            r_ok = svc.navigate(f"{srv.base_url}/success", auto_launch=False)
            assert r_ok.status == BrowserNavigationStatus.SUCCESS

            # 2. HTTP 404, 403, 429, 503
            r_404 = svc.navigate(f"{srv.base_url}/not-found", auto_launch=False)
            assert r_404.status == BrowserNavigationStatus.HTTP_ERROR and r_404.http_status == 404
            assert svc.failure_status()["last_failure"]["error_code"] == "HTTP_NOT_FOUND"

            r_403 = svc.navigate(f"{srv.base_url}/forbidden", auto_launch=False)
            assert r_403.http_status == 403
            assert svc.failure_status()["last_failure"]["error_code"] == "HTTP_FORBIDDEN"

            r_429 = svc.navigate(f"{srv.base_url}/rate-limited", auto_launch=False)
            assert r_429.http_status == 429
            assert svc.failure_status()["last_failure"]["error_code"] == "RATE_LIMITED"

            r_503 = svc.navigate(f"{srv.base_url}/service-unavailable", auto_launch=False)
            assert r_503.http_status == 503
            assert svc.failure_status()["last_failure"]["error_code"] == "HTTP_SERVER_ERROR"

            # 3. Bounded timeout
            r_to = svc.navigate(f"{srv.base_url}/delayed-response", auto_launch=False, timeout_seconds=1.0)
            assert r_to.status == BrowserNavigationStatus.TIMEOUT
            assert svc.failure_status()["last_failure"]["error_code"] == "TIMEOUT"

            # 4. Login, Consent, Challenge restrictions
            for route, exp_state in (
                ("/login-required", "LOGIN_REQUIRED"),
                ("/consent-required", "CONSENT_REQUIRED"),
                ("/challenge", "CAPTCHA_OR_CHALLENGE"),
            ):
                svc.navigate(f"{srv.base_url}{route}", auto_launch=False)
                re_res = svc.recovery_reinspect()
                assert re_res["page_state"] == exp_state, (route, re_res)
                assert re_res["replayed_previous_mutation"] is False
            steps["restrictions"] = "PASS"

            # 4b. Unsupported layout fails safely without clicking arbitrary link
            svc.navigate(f"{srv.base_url}/unsupported-layout", auto_launch=False)
            un_res = svc.play_result(index=1)
            assert un_res.error_code == "DOM_LAYOUT_UNRECOGNIZED", un_res
            assert un_res.destination_verified is False
            steps["unsupported_layout"] = "PASS"

            # 5. Original blueprint first-video checkpoint (v1 layout + changed layout)
            svc.navigate(f"{srv.base_url}/search?q=python", auto_launch=False)
            play1 = svc.play_result(index=1)
            assert play1.destination_verified is True
            assert play1.playback_verified is True
            assert "first_eligible_001" in (play1.destination_url or "")
            steps["checkpoint_original_layout"] = "PASS"

            svc.navigate(f"{srv.base_url}/changed-layout", auto_launch=False)
            play2 = svc.play_result(index=1)
            assert play2.destination_verified is True
            assert play2.playback_verified is True
            assert "first_eligible_001" in (play2.destination_url or "")
            steps["checkpoint_changed_layout"] = "PASS"

            # 6. Offline context simulation
            backend = svc._sessions.get_active_backend()
            assert backend is not None and hasattr(backend, "set_context_offline")
            backend.set_context_offline(True)
            r_off = svc.navigate(f"{srv.base_url}/success", auto_launch=False)
            assert r_off.status == BrowserNavigationStatus.FAILED
            steps["offline_context_emulation"] = r_off.error_code
            backend.set_context_offline(False)

            # 7. Close & disconnected check
            close_r = svc.close()
            assert close_r.status == BrowserNavigationStatus.SUCCESS
            assert svc.status().status == BrowserSessionStatus.CLOSED
            steps["cleanup"] = "PASS"
        finally:
            if svc.status().status == BrowserSessionStatus.RUNNING:
                svc.close()
    return {"passed": True, "steps": steps}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run JARVIS Lite offline real-browser failure & checkpoint smoke test.")
    parser.add_argument("--headed", action="store_true", help="Use visible browser window.")
    parser.add_argument("--json", action="store_true", help="Emit JSON output.")
    parser.add_argument("--save-evidence", action="store_true", help="Save source-bound smoke evidence under data/test_reports/.")
    args = parser.parse_args(argv)
    out = run_browser_failure_smoke(headless=not args.headed)
    if args.save_evidence and out.get("passed"):
        from datetime import datetime, timezone

        root = resolve_project_root()
        rep_dir = root / "data" / "test_reports"
        rep_dir.mkdir(parents=True, exist_ok=True)
        ev = {
            "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "source_hash": browser_source_revision_hash(root),
            "all_passed": True,
            **out["steps"],
        }
        (rep_dir / "browser_smoke_latest.json").write_text(json.dumps(ev, indent=2), encoding="utf-8")
    if args.json:
        print(json.dumps(out, indent=2))
    else:
        print("Browser failure & Phase 03 checkpoint smoke test PASSED.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
