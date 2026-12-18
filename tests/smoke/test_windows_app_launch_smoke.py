"""Opt-in real Windows application launch smoke test (excluded from default runs)."""

from __future__ import annotations

import os
import platform

import pytest

from niko.core.application import NikoApplication
from niko.tools.application_registry.models import ApplicationLaunchStatus


@pytest.mark.windows_automation
def test_real_windows_notepad_launch_opt_in() -> None:
    if platform.system() != "Windows":
        pytest.skip("Windows-only smoke test.")
    if os.environ.get("Niko_RUN_APP_SMOKE") != "1":
        pytest.skip("Opt-in only: set Niko_RUN_APP_SMOKE=1 to launch Notepad.")

    app = NikoApplication()
    app.initialize()
    try:
        dry = app.command_service.process_text("open notepad --dry-run")
        assert dry.data["application_status"] == ApplicationLaunchStatus.DRY_RUN_VALID.value

        live = app.command_service.process_text("open notepad")
        assert live.data["application_status"] in {
            ApplicationLaunchStatus.LAUNCHED_VERIFIED.value,
            ApplicationLaunchStatus.ALREADY_RUNNING_VERIFIED.value,
        }
    finally:
        app.shutdown()
