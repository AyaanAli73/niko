"""Opt-in real Playwright Chrome/Edge isolated-profile smoke test against local offline HTML fixtures."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.config.paths import resolve_project_root
from jarvis_lite.tools.browser import BrowserToolService
from jarvis_lite.tools.browser_control.models import BrowserNavigationStatus, BrowserSessionStatus
from tests.fixtures.browser.navigation_fixture import BrowserTestFixtureServer


def run_browser_smoke(*, headless: bool = True, online_url: str | None = None, browser: str | None = None) -> dict:
    root = resolve_project_root()
    mgr = ConfigurationManager(project_root=root)
    mgr.load(
        runtime_overrides={
            "automation": {"enabled": True, "browser_enabled": True},
            "browser": {"enabled": True},
        }
    )

    with BrowserTestFixtureServer() as srv:
        svc = BrowserToolService(
            project_root=root,
            config_manager=mgr,
            allow_test_fixture_loopback=True,
        )
        try:
            launch_res = svc.launch(browser=browser, headless=headless)
            if launch_res.status != BrowserNavigationStatus.SUCCESS:
                return {"passed": False, "stage": "launch", "launch": launch_res.to_dict()}

            profile_dir = launch_res.profile_dir
            nav_index = svc.navigate(f"{srv.base_url}/index.html")
            nav_redirect = svc.navigate(f"{srv.base_url}/redirect")
            nav_404 = svc.navigate(f"{srv.base_url}/not_found")
            nav_blocked = svc.navigate("javascript:alert(1)")
            page_info = svc.get_page_info()
            online_res = svc.navigate(online_url) if online_url else None
            close_res = svc.close()
            after_close = svc.status()

            profile_cleaned = bool(profile_dir and not Path(profile_dir).exists())
            passed = (
                launch_res.status == BrowserNavigationStatus.SUCCESS
                and nav_index.status == BrowserNavigationStatus.SUCCESS
                and "JARVIS Offline Test Home" in (nav_index.page_title or "")
                and nav_redirect.status == BrowserNavigationStatus.SUCCESS
                and nav_redirect.redirected
                and nav_404.status == BrowserNavigationStatus.HTTP_ERROR
                and nav_404.http_status == 404
                and nav_blocked.status == BrowserNavigationStatus.BLOCKED
                and close_res.status == BrowserNavigationStatus.SUCCESS
                and after_close.status == BrowserSessionStatus.CLOSED
                and profile_cleaned
            )
            return {
                "passed": passed,
                "launch": launch_res.to_dict(),
                "nav_index": nav_index.to_dict(),
                "nav_redirect": nav_redirect.to_dict(),
                "nav_404": nav_404.to_dict(),
                "nav_blocked": nav_blocked.to_dict(),
                "page_info_before_close": page_info.to_dict(),
                "online_navigation": online_res.to_dict() if online_res else None,
                "close": close_res.to_dict(),
                "profile_cleaned": profile_cleaned,
            }
        finally:
            svc.close_owned_resources()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m scripts.browser_smoke_test",
        description="Run opt-in real Playwright isolated-browser smoke test against offline local fixtures.",
    )
    parser.add_argument("--visible", action="store_true", help="Show the real isolated Chrome/Edge window.")
    parser.add_argument("--browser", default=None, help="Optional channel ('chrome' or 'edge').")
    parser.add_argument("--online", default=None, help="Optional HTTPS URL to test online navigation.")
    parser.add_argument("--json", action="store_true", help="Output JSON only.")
    args = parser.parse_args(argv)

    result = run_browser_smoke(headless=not args.visible, online_url=args.online, browser=args.browser)
    if args.json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
    else:
        print(f"Browser smoke passed: {result.get('passed')}")
        if not result.get("passed"):
            print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0 if result.get("passed") else 1


if __name__ == "__main__":
    sys.exit(main())
