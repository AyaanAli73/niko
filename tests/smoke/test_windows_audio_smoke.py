"""Opt-in Windows Core Audio smoke test (never runs during default pytest)."""

from __future__ import annotations

import os

import pytest

from scripts.system_controls_smoke_test import run_audio_smoke


@pytest.mark.windows_automation
def test_controlled_windows_audio_smoke() -> None:
    authorize = os.environ.get("JARVIS_RUN_AUDIO_SMOKE") == "1"
    if not authorize:
        pytest.skip("Set JARVIS_RUN_AUDIO_SMOKE=1 to run live volume mutation/restore smoke test.")
    out = run_audio_smoke(authorize_real_change=True, test_volume_percent=25)
    assert out.passed, out.message
