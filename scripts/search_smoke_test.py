"""Opt-in Playwright isolated-browser smoke test for Google/YouTube search (offline loopback fixture + optional online mode)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.config.paths import resolve_project_root
from jarvis_lite.tools.browser import BrowserToolService
from jarvis_lite.tools.browser_control.search.models import (
    SearchOutcome,
    SearchProvider,
    SearchRequest,
)
from jarvis_lite.tools.browser_control.search.providers import SearchProviderRegistry
from jarvis_lite.tools.browser_control.search.search_service import SearchToolService
from tests.fixtures.browser.search_fixture_server import SearchTestFixtureServer


def run_offline_search_smoke(*, headless: bool = True, browser: str | None = None) -> dict[str, Any]:
    """Run real isolated Chrome/Edge against local 127.0.0.1 Google/YouTube fixtures."""
    root = resolve_project_root()
    mgr = ConfigurationManager(project_root=root)
    mgr.load(
        runtime_overrides={
            "automation": {"enabled": True, "browser_enabled": True},
            "browser": {"enabled": True},
            "search": {"enabled": True},
        }
    )

    with SearchTestFixtureServer() as srv:
        reg = SearchProviderRegistry(default_provider_id="google")
        reg.register_test_provider(
            SearchProvider(
                provider_id="google",
                display_name="Google Fixture",
                aliases=("google",),
                scheme="http",
                canonical_host=srv.host_port,
                search_path="/search",
                query_parameter_name="q",
                allowed_navigation_hosts=(srv.host_port,),
            )
        )
        reg.register_test_provider(
            SearchProvider(
                provider_id="youtube",
                display_name="YouTube Fixture",
                aliases=("youtube", "yt"),
                scheme="http",
                canonical_host=srv.host_port,
                search_path="/results",
                query_parameter_name="search_query",
                allowed_navigation_hosts=(srv.host_port,),
            )
        )

        browser_svc = BrowserToolService(
            project_root=root,
            config_manager=mgr,
            allow_test_fixture_loopback=True,
        )
        search_svc = SearchToolService(
            browser_service=browser_svc,
            config_manager=mgr,
            provider_registry=reg,
            allow_test_fixture_loopback=True,
        )

        try:
            launch_res = browser_svc.launch(browser=browser, headless=headless)
            profile_dir = launch_res.profile_dir
            sid = launch_res.session_id

            g_en = search_svc.search_google("Python programming tutorial", request_id="smoke_g_en")
            g_cpp = search_svc.search_google("C++ tutorial", request_id="smoke_g_cpp")
            g_amp = search_svc.search_google("React & Node.js", request_id="smoke_g_amp")
            g_hi = search_svc.search_google("पाइथन प्रोग्रामिंग कैसे सीखें", request_id="smoke_g_hi")
            y_en = search_svc.search_youtube("Blender animation tutorial", request_id="smoke_y_en")
            mismatch = search_svc.search_google("__trigger_mismatch__", request_id="smoke_mismatch")
            rate_lim = search_svc.search_google("__trigger_429__", request_id="smoke_429")
            consent = search_svc.search_google("__trigger_consent__", request_id="smoke_consent")

            session_reused = all(
                r.browser_session_id == sid for r in (g_en, g_cpp, g_amp, g_hi, y_en)
            )
            close_res = browser_svc.close()
            profile_cleaned = bool(profile_dir and not Path(profile_dir).exists())

            passed = (
                g_en.outcome == SearchOutcome.SEARCH_NAVIGATION_VERIFIED
                and g_cpp.outcome == SearchOutcome.SEARCH_NAVIGATION_VERIFIED
                and g_cpp.observed_query == "C++ tutorial"
                and g_amp.outcome == SearchOutcome.SEARCH_NAVIGATION_VERIFIED
                and g_amp.observed_query == "React & Node.js"
                and g_hi.outcome == SearchOutcome.SEARCH_NAVIGATION_VERIFIED
                and g_hi.observed_query == "पाइथन प्रोग्रामिंग कैसे सीखें"
                and y_en.outcome == SearchOutcome.SEARCH_NAVIGATION_VERIFIED
                and y_en.observed_query == "Blender animation tutorial"
                and mismatch.outcome == SearchOutcome.SEARCH_QUERY_MISMATCH
                and rate_lim.outcome == SearchOutcome.HTTP_ERROR
                and rate_lim.error_code == "SEARCH_RATE_LIMITED"
                and consent.outcome == SearchOutcome.USER_ATTENTION_REQUIRED
                and session_reused
                and profile_cleaned
            )
            return {
                "passed": passed,
                "mode": "offline_loopback_fixture",
                "session_id": sid,
                "session_reused_across_all": session_reused,
                "profile_cleaned": profile_cleaned,
                "close_cleanup_state": close_res.cleanup_state,
                "checks": {
                    "google_en": g_en.to_safe_observed_state(),
                    "google_cpp": {**g_cpp.to_safe_observed_state(), "duration_ms": g_cpp.duration_ms},
                    "google_amp": g_amp.to_safe_observed_state(),
                    "google_hindi": g_hi.to_safe_observed_state(),
                    "youtube_en": {**y_en.to_safe_observed_state(), "duration_ms": y_en.duration_ms},
                    "query_mismatch": mismatch.to_safe_observed_state(),
                    "http_429": rate_lim.to_safe_observed_state(),
                    "consent_redirect": consent.to_safe_observed_state(),
                },
            }
        finally:
            search_svc.clear_session_state()
            browser_svc.close_owned_resources()


def run_online_search_smoke(
    *,
    provider: str = "google",
    query: str = "Python programming tutorial",
    headless: bool = False,
) -> dict[str, Any]:
    """Explicitly opt-in live online search test sending one authorized query."""
    root = resolve_project_root()
    mgr = ConfigurationManager(project_root=root)
    mgr.load(
        runtime_overrides={
            "automation": {"enabled": True, "browser_enabled": True},
            "browser": {"enabled": True, "allow_internet": True},
            "search": {"enabled": True},
        }
    )
    browser_svc = BrowserToolService(project_root=root, config_manager=mgr)
    search_svc = SearchToolService(browser_service=browser_svc, config_manager=mgr)
    try:
        browser_svc.launch(headless=headless)
        res = search_svc.execute_search(
            SearchRequest(
                request_id="smoke_online",
                provider_id=provider,
                query=query,
                browser_mode="managed",
            )
        )
        close_res = browser_svc.close()
        return {
            "passed": res.outcome
            in {SearchOutcome.SEARCH_NAVIGATION_VERIFIED, SearchOutcome.USER_ATTENTION_REQUIRED},
            "mode": "online",
            "outcome": res.outcome.value,
            "http_status": res.http_status,
            "duration_ms": res.duration_ms,
            "error_code": res.error_code,
            "message": res.message,
            "close_cleanup_state": close_res.cleanup_state,
        }
    finally:
        search_svc.clear_session_state()
        browser_svc.close_owned_resources()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m scripts.search_smoke_test",
        description="Run opt-in real browser Google/YouTube search smoke verification.",
    )
    parser.add_argument("--visible", action="store_true", help="Show the isolated Chrome/Edge window.")
    parser.add_argument("--browser", default=None, help="Optional browser ('chrome' or 'edge').")
    parser.add_argument("--online", action="store_true", help="Run explicit live internet test instead of offline fixture.")
    parser.add_argument("--allow-online", action="store_true", help="Required confirmation flag for --online.")
    parser.add_argument("--provider", default="google", help="Provider for --online ('google' or 'youtube').")
    parser.add_argument("--query", default="Python programming tutorial", help="Query for --online test.")
    parser.add_argument("--json", action="store_true", help="Output JSON only.")
    args = parser.parse_args(argv)

    if args.online:
        if not args.allow_online:
            print("Online search requires explicit --allow-online authorization flag.", file=sys.stderr)
            return 2
        result = run_online_search_smoke(
            provider=args.provider,
            query=args.query,
            headless=not args.visible,
        )
    else:
        result = run_offline_search_smoke(headless=not args.visible, browser=args.browser)

    if args.json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
    else:
        print(f"Search smoke passed: {result.get('passed')} (mode={result.get('mode')})")
        if not result.get("passed"):
            print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0 if result.get("passed") else 1


if __name__ == "__main__":
    sys.exit(main())
