"""Real-browser opt-in offline smoke test for Part 3.4 managed browser tabs and navigation history."""

from __future__ import annotations

import argparse
import json
from typing import Any

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.config.paths import resolve_project_root
from jarvis_lite.tools.browser import BrowserToolService
from jarvis_lite.tools.browser_control.models import BrowserNavigationStatus
from jarvis_lite.tools.browser_control.tabs.models import TabOperationStatus
from tests.fixtures.browser.media_fixture_server import MediaAndTabsFixtureServer


def run_tabs_smoke(*, headless: bool = True) -> dict[str, Any]:
    root = resolve_project_root()
    mgr = ConfigurationManager(project_root=root)
    mgr.load()
    svc = BrowserToolService(
        project_root=root,
        config_manager=mgr,
        allow_test_fixture_loopback=True,
    )
    steps: dict[str, Any] = {}
    with MediaAndTabsFixtureServer() as srv:
        try:
            launch = svc.launch(headless=headless, profile_mode="ephemeral")
            steps["launch"] = launch.to_dict()
            assert launch.status == BrowserNavigationStatus.SUCCESS, launch.message

            nav1 = svc.navigate(f"{srv.base_url}/tab_one.html", auto_launch=False)
            assert nav1.status == BrowserNavigationStatus.SUCCESS
            nav2 = svc.navigate(f"{srv.base_url}/tab_two.html", auto_launch=False)
            assert nav2.status == BrowserNavigationStatus.SUCCESS

            back_res = svc.back()
            steps["back"] = back_res.to_dict()
            assert back_res.status == TabOperationStatus.SUCCESS and "tab_one.html" in (back_res.current_url or "")

            fwd_res = svc.forward()
            steps["forward"] = fwd_res.to_dict()
            assert fwd_res.status == TabOperationStatus.SUCCESS and "tab_two.html" in (fwd_res.current_url or "")

            rel_res = svc.reload()
            steps["reload"] = rel_res.to_dict()
            assert rel_res.status == TabOperationStatus.SUCCESS

            t_new = svc.new_tab(target=f"{srv.base_url}/tab_three.html")
            steps["new_tab"] = t_new.to_dict()
            assert t_new.status == TabOperationStatus.SUCCESS and t_new.tab_count == 2

            t_list = svc.list_tabs()
            steps["list_tabs"] = t_list.to_dict()
            assert t_list.status == TabOperationStatus.SUCCESS and t_list.tab_count == 2

            t_sel = svc.select_tab(index=1)
            steps["select_tab_1"] = t_sel.to_dict()
            assert t_sel.status == TabOperationStatus.SUCCESS and t_sel.active_page_id == "P1"

            t_next = svc.next_tab()
            steps["next_tab"] = t_next.to_dict()
            assert t_next.status == TabOperationStatus.SUCCESS and t_next.active_page_id != "P1"

            t_unconf = svc.close_tab(index=2, confirmed=False)
            steps["close_unconfirmed"] = t_unconf.to_dict()
            assert t_unconf.status == TabOperationStatus.CONFIRMATION_REQUIRED
            assert t_unconf.error_code == "TAB_CLOSE_REQUIRES_CONFIRMATION"

            t_close = svc.close_tab(index=2, confirmed=True)
            steps["close_confirmed"] = t_close.to_dict()
            assert t_close.status == TabOperationStatus.SUCCESS and t_close.tab_count == 1

            t_last = svc.close_tab(confirmed=True)
            steps["close_last_blocked"] = t_last.to_dict()
            assert t_last.status == TabOperationStatus.BLOCKED and t_last.error_code == "TAB_OPERATION_DISABLED"
        finally:
            close_res = svc.close()
            steps["close"] = close_res.to_dict()
    return {"passed": True, "steps": steps}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run JARVIS Lite offline real-browser tabs & history smoke test.")
    parser.add_argument("--headed", action="store_true", help="Run visible browser window instead of headless.")
    parser.add_argument("--json", action="store_true", help="Emit structured JSON summary.")
    args = parser.parse_args(argv)
    out = run_tabs_smoke(headless=not args.headed)
    if args.json:
        print(json.dumps(out, indent=2))
    else:
        print("Tabs & history smoke test PASSED: back/forward/reload + new/list/select/next/confirmed close verified.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
