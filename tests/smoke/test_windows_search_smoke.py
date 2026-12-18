"""Opt-in real Playwright Chrome/Edge offline loopback fixture smoke test for Part 3.2 search."""

from __future__ import annotations

import os

import pytest

from scripts.search_smoke_test import run_offline_search_smoke


@pytest.mark.windows_automation
@pytest.mark.browser_automation
def test_real_isolated_browser_search_fixture_smoke() -> None:
    if os.environ.get("JARVIS_RUN_BROWSER_SMOKE") != "1":
        pytest.skip("Set JARVIS_RUN_BROWSER_SMOKE=1 to run real isolated-browser search smoke test.")
    res = run_offline_search_smoke(headless=True)
    assert res["passed"] is True
    assert res["session_reused_across_all"] is True
    assert res["profile_cleaned"] is True
