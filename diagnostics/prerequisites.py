"""Development prerequisite detection (read-only, no auto-installation)."""

from __future__ import annotations

import importlib.util
import os
import platform
import shutil
import subprocess
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any


@dataclass
class PrerequisiteItem:
    """Status of a single development prerequisite."""

    name: str
    category: str  # "required", "optional", "future"
    status: str  # "available", "missing", "incompatible", "unknown", "not_required_yet"
    version: str | None = None
    recommendation: str | None = None

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable dictionary representation."""
        return asdict(self)


@dataclass
class PrerequisiteStatus:
    """Aggregated development prerequisite check results."""

    items: list[PrerequisiteItem]
    all_required_available: bool

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable dictionary representation."""
        return {
            "items": [item.to_dict() for item in self.items],
            "all_required_available": self.all_required_available,
        }


def _run_version_cmd(args: list[str], timeout_sec: int = 3) -> str | None:
    """Run a fixed version command and return its first non-empty output line."""
    try:
        proc = subprocess.run(
            args,
            capture_output=True,
            text=True,
            timeout=timeout_sec,
            check=False,
        )
        if proc.returncode != 0:
            return None
        for line in proc.stdout.splitlines():
            stripped = line.strip()
            if stripped:
                return stripped
        return None
    except (subprocess.TimeoutExpired, OSError):
        return None


def _check_python_314() -> PrerequisiteItem:
    """Check if Python 3.14 is the current interpreter or available via py launcher."""
    if sys.version_info[:2] == (3, 14):
        return PrerequisiteItem(
            name="python_3_14",
            category="required",
            status="available",
            version=platform.python_version(),
        )
    if platform.system() == "Windows" and shutil.which("py"):
        ver = _run_version_cmd(["py", "-3.14", "--version"])
        if ver:
            return PrerequisiteItem(
                name="python_3_14",
                category="required",
                status="available",
                version=ver.replace("Python ", ""),
            )
    return PrerequisiteItem(
        name="python_3_14",
        category="required",
        status="missing",
        version=None,
        recommendation="Install Python 3.14 x64 from python.org for the project venv.",
    )


def _check_chrome() -> PrerequisiteItem:
    """Check if Google Chrome is installed in standard Windows locations."""
    if shutil.which("chrome"):
        return PrerequisiteItem(name="chrome", category="optional", status="available")
    candidates = [
        Path(os.environ.get("PROGRAMFILES", r"C:\Program Files"))
        / "Google/Chrome/Application/chrome.exe",
        Path(os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)"))
        / "Google/Chrome/Application/chrome.exe",
        Path(os.environ.get("LOCALAPPDATA", ""))
        / "Google/Chrome/Application/chrome.exe",
    ]
    for path in candidates:
        if path.is_file():
            return PrerequisiteItem(name="chrome", category="optional", status="available")
    return PrerequisiteItem(
        name="chrome",
        category="optional",
        status="missing",
        recommendation="Install Google Chrome if browser automation (Phase 03) will target Chrome.",
    )


def collect_prerequisites() -> PrerequisiteStatus:
    """Check required and optional development prerequisites without modifying the system."""
    items: list[PrerequisiteItem] = []

    # 1. Current Python interpreter
    py_arch = platform.architecture()[0]
    py_status = "available" if py_arch == "64bit" else "incompatible"
    items.append(
        PrerequisiteItem(
            name="python_interpreter",
            category="required",
            status=py_status,
            version=f"{platform.python_version()} ({py_arch})",
            recommendation=None
            if py_status == "available"
            else "Use a 64-bit Python interpreter.",
        )
    )

    # 2. Python 3.14
    items.append(_check_python_314())

    # 3. Pip
    pip_ver = _run_version_cmd([sys.executable, "-m", "pip", "--version"])
    items.append(
        PrerequisiteItem(
            name="pip",
            category="required",
            status="available" if pip_ver else "missing",
            version=pip_ver.split()[1] if pip_ver and len(pip_ver.split()) > 1 else pip_ver,
            recommendation=None if pip_ver else "Ensure pip is installed (python -m ensurepip).",
        )
    )

    # 4. Git
    git_ver = _run_version_cmd(["git", "--version"]) if shutil.which("git") else None
    items.append(
        PrerequisiteItem(
            name="git",
            category="required",
            status="available" if git_ver else "missing",
            version=git_ver.replace("git version ", "") if git_ver else None,
            recommendation=None if git_ver else "Install Git for Windows from git-scm.com.",
        )
    )

    # 5. PowerShell
    ps_ver = (
        _run_version_cmd(
            ["powershell", "-NoProfile", "-Command", "$PSVersionTable.PSVersion.ToString()"]
        )
        if shutil.which("powershell")
        else None
    )
    items.append(
        PrerequisiteItem(
            name="powershell",
            category="required",
            status="available" if ps_ver else "missing",
            version=ps_ver,
            recommendation=None if ps_ver else "PowerShell is required for Windows diagnostics.",
        )
    )

    # 6. Tkinter
    has_tk = importlib.util.find_spec("tkinter") is not None
    items.append(
        PrerequisiteItem(
            name="tkinter",
            category="optional",
            status="available" if has_tk else "missing",
            recommendation=None if has_tk else "Reinstall Python with Tcl/Tk support for Phase 11 UI.",
        )
    )

    # 7. Virtual environment support (venv)
    has_venv = importlib.util.find_spec("venv") is not None
    items.append(
        PrerequisiteItem(
            name="venv",
            category="required",
            status="available" if has_venv else "missing",
            recommendation=None if has_venv else "Install Python venv module.",
        )
    )

    # 8. Psutil
    has_psutil = importlib.util.find_spec("psutil") is not None
    items.append(
        PrerequisiteItem(
            name="psutil",
            category="optional",
            status="available" if has_psutil else "missing",
            recommendation=None
            if has_psutil
            else "Install psutil for richer CPU/RAM metrics: pip install -r requirements-audit.txt",
        )
    )

    # 9. VS Code
    has_vscode = shutil.which("code") is not None
    items.append(
        PrerequisiteItem(
            name="vscode",
            category="optional",
            status="available" if has_vscode else "missing",
            recommendation=None if has_vscode else "Install VS Code or another code editor.",
        )
    )

    # 10. Chrome
    items.append(_check_chrome())

    all_required = all(
        item.status == "available"
        for item in items
        if item.category == "required"
    )

    return PrerequisiteStatus(items=items, all_required_available=all_required)
