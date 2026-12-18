"""Operating system and Python runtime compatibility detection."""

from __future__ import annotations

import os
import platform
import sys
from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class SystemInfo:
    """Structured operating system and Python architecture information."""

    os_name: str
    windows_edition: str | None
    windows_version: str | None
    windows_build: int | None
    os_architecture: str
    python_architecture: str
    python_version: str
    supports_x64_runtime: bool
    is_os_compatible: bool
    compatibility_notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable dictionary representation."""
        return asdict(self)


def _detect_os_architecture() -> str:
    """Detect the underlying OS architecture, even under 32-bit WOW64 Python."""
    arch_w6432 = os.environ.get("PROCESSOR_ARCHITEW6432")
    if arch_w6432:
        return arch_w6432
    proc_arch = os.environ.get("PROCESSOR_ARCHITECTURE")
    if proc_arch:
        return proc_arch
    return platform.machine() or "unknown"


def collect_system_info() -> SystemInfo:
    """Collect OS version, edition, build, and architecture compatibility."""
    os_name = platform.system() or "unknown"
    python_arch = platform.architecture()[0] or "unknown"
    python_version = platform.python_version()
    os_arch = _detect_os_architecture()
    notes: list[str] = []

    windows_edition: str | None = None
    windows_version: str | None = None
    windows_build: int | None = None
    is_os_compatible = False

    if os_name == "Windows":
        windows_version = platform.release() or None
        try:
            win_ver = sys.getwindowsversion()
            windows_build = int(win_ver.build)
        except (AttributeError, OSError):
            windows_build = None

        if hasattr(platform, "win32_edition"):
            try:
                edition = platform.win32_edition()
                windows_edition = edition if edition else None
            except OSError:
                windows_edition = None

        # Windows 10/11 are major version 10 (build >= 10240)
        if windows_version in {"10", "11"} or (
            windows_build is not None and windows_build >= 10240
        ):
            is_os_compatible = True
        else:
            notes.append(
                f"Windows version '{windows_version or 'unknown'}' "
                f"(build {windows_build}) is older than Windows 10/11."
            )
    else:
        notes.append(
            f"Unsupported operating system '{os_name}'. "
            "JARVIS Lite targets Windows 10/11 x64."
        )

    is_os_x64 = os_arch.upper() in {"AMD64", "X86_64", "X64"}
    is_py_64bit = python_arch == "64bit"

    if not is_os_x64:
        notes.append(
            f"OS architecture '{os_arch}' is not x64 (AMD64). "
            "Planned local AI runtimes require Windows x64."
        )

    if is_os_x64 and not is_py_64bit:
        notes.append(
            "64-bit OS detected, but Python is running in 32-bit mode. "
            "Use 64-bit Python 3.14+ for JARVIS Lite."
        )

    supports_x64_runtime = is_os_compatible and is_os_x64 and is_py_64bit

    return SystemInfo(
        os_name=os_name,
        windows_edition=windows_edition,
        windows_version=windows_version,
        windows_build=windows_build,
        os_architecture=os_arch,
        python_architecture=python_arch,
        python_version=python_version,
        supports_x64_runtime=supports_x64_runtime,
        is_os_compatible=is_os_compatible,
        compatibility_notes=notes,
    )
