"""Windows-specific foundation smoke checks (non-mocked invariants)."""

from __future__ import annotations

import platform
import tkinter as tk

import pytest

from diagnostics.audit import run_hardware_audit
from diagnostics.hardware import collect_memory_info, collect_storage_info
from diagnostics.system_info import collect_system_info
from jarvis_lite.config.paths import resolve_project_root


@pytest.mark.windows
@pytest.mark.smoke
def test_windows_system_and_hardware_invariants() -> None:
    if platform.system() != "Windows":
        pytest.skip("Windows-only smoke test.")

    sys_info = collect_system_info()
    assert sys_info.os_name == "Windows"
    assert sys_info.python_architecture == "64bit"
    assert sys_info.supports_x64_runtime is True

    mem = collect_memory_info()
    assert mem.total_mib is not None and mem.total_mib > 0
    assert mem.available_mib is not None and 0 <= mem.available_mib <= mem.total_mib

    storage = collect_storage_info(resolve_project_root())
    assert storage.project_free_gib is not None and storage.project_free_gib >= 0


@pytest.mark.windows
@pytest.mark.smoke
def test_windows_hardware_audit_and_tkinter_smoke() -> None:
    if platform.system() != "Windows":
        pytest.skip("Windows-only smoke test.")

    report = run_hardware_audit(sample_seconds=1.0, scenario="smoke-test")
    assert report.audit_status in {"completed", "partial"}
    assert report.profile_recommendation["recommended_hardware_profile"] in {
        "Ultra Lite",
        "Balanced",
        "Enhanced",
    }

    root = tk.Tk()
    root.withdraw()
    root.update_idletasks()
    root.destroy()
