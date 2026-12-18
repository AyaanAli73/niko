"""Opt-in real Windows Chrome smoke test for Part 3.5 failures & Phase 03 checkpoints."""

from __future__ import annotations

import os

import pytest

from scripts.browser_failure_smoke_test import run_browser_failure_smoke

RUN_REAL_SMOKE = os.environ.get("JARVIS_RUN_BROWSER_SMOKE", "").strip() == "1"


@pytest.mark.smoke
@pytest.mark.browser_automation
@pytest.mark.skipif(
    not RUN_REAL_SMOKE,
    reason="Set JARVIS_RUN_BROWSER_SMOKE=1 to run real Chrome Part 3.5 failure & checkpoint smoke tests.",
)
def test_real_windows_browser_failure_and_checkpoints_smoke() -> None:
    out = run_browser_failure_smoke(headless=True)
    assert out["passed"] is True
    assert out["steps"]["checkpoint_original_layout"] == "PASS"
    assert out["steps"]["checkpoint_changed_layout"] == "PASS"
