"""Read-only Windows Registry App Paths reader using stdlib winreg."""

from __future__ import annotations

import os
import platform

try:
    import winreg
except ImportError:
    winreg = None  # type: ignore[assignment]

_APP_PATHS_SUBKEY = r"Software\Microsoft\Windows\CurrentVersion\App Paths"


def _clean_registry_path(raw: str) -> str:
    cleaned = raw.strip()
    if cleaned.startswith('"') and cleaned.endswith('"') and len(cleaned) >= 2:
        cleaned = cleaned[1:-1]
    return os.path.expandvars(cleaned).strip()


def read_app_paths_executable(exe_key_name: str) -> str | None:
    """Query HKCU/HKLM App Paths (read-only) for an executable path."""
    if platform.system() != "Windows" or winreg is None:
        return None

    subkey_path = f"{_APP_PATHS_SUBKEY}\\{exe_key_name}"
    hives = (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE)
    views = (
        winreg.KEY_READ | winreg.KEY_WOW64_64KEY,
        winreg.KEY_READ | winreg.KEY_WOW64_32KEY,
    )

    for hive in hives:
        for access in views:
            try:
                with winreg.OpenKey(hive, subkey_path, 0, access) as key:
                    val, _ = winreg.QueryValueEx(key, "")
                    if isinstance(val, str) and val.strip():
                        return _clean_registry_path(val)
            except OSError:
                continue
    return None
