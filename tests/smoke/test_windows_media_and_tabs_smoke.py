"""Opt-in real Windows browser smoke tests for Part 3.4 media and tabs (requires JARVIS_RUN_BROWSER_SMOKE=1)."""

from __future__ import annotations

import os

import pytest

from scripts.media_smoke_test import run_media_smoke
from scripts.tabs_smoke_test import run_tabs_smoke

RUN_REAL_SMOKE = os.environ.get("JARVIS_RUN_BROWSER_SMOKE", "").strip() == "1"


@pytest.mark.smoke
@pytest.mark.browser_automation
@pytest.mark.skipif(
    not RUN_REAL_SMOKE,
    reason="Set JARVIS_RUN_BROWSER_SMOKE=1 to run real Windows Chrome/Edge Part 3.4 offline fixture smoke tests.",
)
def test_real_windows_browser_media_and_tabs_smoke() -> None:
    media_out = run_media_smoke(headless=True)
    assert media_out["passed"] is True

    tabs_out = run_tabs_smoke(headless=True)
    assert tabs_out["passed"] is True
