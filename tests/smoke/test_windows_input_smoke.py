"""Opt-in real Windows desktop input smoke test (never runs in default pytest)."""

from __future__ import annotations

import os

import pytest

from scripts.input_smoke_test import run_controlled_smoke


@pytest.mark.windows_automation
def test_controlled_windows_input_smoke() -> None:
    if os.environ.get("JARVIS_RUN_INPUT_SMOKE") != "1":
        pytest.skip("Set JARVIS_RUN_INPUT_SMOKE=1 to run live isolated Windows input smoke test.")
    outcome = run_controlled_smoke(dry_run=False)
    assert outcome.passed, outcome.message
