"""Opt-in real Windows window-management smoke test using a disposable Notepad window."""

from __future__ import annotations

import os
import platform

import pytest

from jarvis_lite.core.application import JarvisApplication


@pytest.mark.windows_automation
def test_real_windows_notepad_window_smoke() -> None:
    if platform.system() != "Windows":
        pytest.skip("Windows-only smoke test.")
    if os.environ.get("JARVIS_RUN_WINDOW_SMOKE") != "1":
        pytest.skip("Opt-in only: set JARVIS_RUN_WINDOW_SMOKE=1 to manipulate a disposable Notepad window.")

    app = JarvisApplication()
    app.initialize()
    try:
        res_open = app.command_service.process_text("open notepad")
        assert res_open.status.value in {"SUCCESS", "WARNING"}
        res_min = app.command_service.process_text("minimize notepad")
        assert res_min.status.value in {"SUCCESS", "WARNING"}
        res_res = app.command_service.process_text("restore notepad")
        assert res_res.status.value in {"SUCCESS", "WARNING"}
    finally:
        app.shutdown()
