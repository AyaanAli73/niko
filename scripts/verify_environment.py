"""Lightweight environment verification utility for JARVIS Lite (Phase 01, Part 1.2)."""

from __future__ import annotations

import argparse
import importlib
import importlib.metadata
import importlib.util
import json
import os
import platform
import struct
import sys
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from jarvis_lite.project_info import APP_NAME, REQUIRED_PYTHON, VERSION

STDLIB_MODULES = (
    "pathlib",
    "json",
    "sqlite3",
    "logging",
    "argparse",
    "threading",
    "queue",
    "tomllib",
    "venv",
    "importlib",
)

REQUIRED_PROJECT_FILES = (
    "pyproject.toml",
    "jarvis_lite/project_info.py",
    "requirements/base.txt",
    "requirements/development.txt",
    "diagnostics/audit.py",
    "scripts/hardware_audit.py",
)


@dataclass
class EnvironmentCheck:
    """Result of a single environment verification check."""

    identifier: str
    display_name: str
    status: str  # PASS, WARNING, FAILED, OPTIONAL, UNKNOWN, NOT_REQUIRED_YET
    required: bool
    detected_version: str | None = None
    expected_version: str | None = None
    message: str = ""
    remediation: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class EnvironmentReport:
    """Structured environment verification report."""

    schema_version: str
    project_name: str
    project_version: str
    timestamp: str
    platform: dict[str, Any]
    python: dict[str, Any]
    virtual_environment: dict[str, Any]
    checks: list[EnvironmentCheck] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    readiness: str = "incomplete_setup"

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["checks"] = [c.to_dict() for c in self.checks]
        return data

    def to_json(self, indent: int = 2) -> str:
        return json.dumps(self.to_dict(), indent=indent, ensure_ascii=False)


def _pkg_version(name: str) -> str | None:
    if importlib.util.find_spec(name) is None:
        return None
    try:
        return importlib.metadata.version(name)
    except importlib.metadata.PackageNotFoundError:
        return "installed"


def _check_tkinter(run_smoke: bool = False) -> EnvironmentCheck:
    if importlib.util.find_spec("tkinter") is None:
        return EnvironmentCheck(
            identifier="tkinter",
            display_name="Tkinter",
            status="FAILED",
            required=False,
            message="tkinter module not found.",
            remediation="Reinstall Python with Tcl/Tk support.",
        )
    try:
        tk = importlib.import_module("tkinter")
        tcl_ver = str(getattr(tk, "TclVersion", "unknown"))
        if run_smoke:
            root = tk.Tk()
            root.withdraw()
            root.update_idletasks()
            root.destroy()
            msg = f"Tkinter smoke test passed (Tcl {tcl_ver})."
        else:
            msg = f"Tkinter importable (Tcl {tcl_ver}); GUI smoke test not run."
        return EnvironmentCheck(
            identifier="tkinter",
            display_name="Tkinter",
            status="PASS",
            required=False,
            detected_version=tcl_ver,
            message=msg,
        )
    except Exception as exc:  # noqa: BLE001
        return EnvironmentCheck(
            identifier="tkinter",
            display_name="Tkinter",
            status="WARNING",
            required=False,
            message=f"Tkinter check failed: {exc}",
            remediation="Verify Tcl/Tk installation.",
        )


def run_environment_verification(
    project_root: Path | None = None,
    development: bool = False,
    tkinter_smoke: bool = False,
) -> EnvironmentReport:
    """Run all lightweight environment checks without network access."""
    root = project_root or Path.cwd()
    checks: list[EnvironmentCheck] = []
    warnings: list[str] = []
    errors: list[str] = []

    py_ver = sys.version_info
    py_ver_str = platform.python_version()
    py_bits = struct.calcsize("P") * 8
    os_name = platform.system()
    os_arch = os.environ.get("PROCESSOR_ARCHITEW6432") or platform.machine() or "unknown"

    # 1. Python version
    py_ok = (py_ver.major, py_ver.minor) == REQUIRED_PYTHON
    checks.append(
        EnvironmentCheck(
            identifier="python_version",
            display_name="Python Version",
            status="PASS" if py_ok else "FAILED",
            required=True,
            detected_version=py_ver_str,
            expected_version=f"{REQUIRED_PYTHON[0]}.{REQUIRED_PYTHON[1]}.x",
            message="Python 3.14 detected." if py_ok else f"Expected Python 3.14.x, found {py_ver_str}.",
            remediation=None if py_ok else "Install Python 3.14 x64 from python.org.",
        )
    )

    # 2. Python architecture
    arch_ok = py_bits == 64
    checks.append(
        EnvironmentCheck(
            identifier="python_arch",
            display_name="Python Architecture",
            status="PASS" if arch_ok else "FAILED",
            required=True,
            detected_version=f"{py_bits}-bit",
            expected_version="64-bit",
            message="64-bit Python interpreter." if arch_ok else "32-bit Python interpreter is unsupported.",
            remediation=None if arch_ok else "Use 64-bit Python 3.14.",
        )
    )

    # 3. OS compatibility
    os_ok = os_name == "Windows" and os_arch.upper() in {"AMD64", "X86_64", "X64"}
    checks.append(
        EnvironmentCheck(
            identifier="os_platform",
            display_name="Windows x64 Platform",
            status="PASS" if os_ok else "FAILED",
            required=True,
            detected_version=f"{os_name} {os_arch}",
            expected_version="Windows AMD64",
            message="Windows x64 detected." if os_ok else f"Unsupported platform: {os_name} {os_arch}.",
        )
    )

    # 4. Virtual environment
    in_venv = sys.prefix != sys.base_prefix
    expected_venv = (root / ".venv").resolve()
    venv_matches = in_venv and Path(sys.prefix).resolve() == expected_venv
    checks.append(
        EnvironmentCheck(
            identifier="virtual_env",
            display_name="Project Virtual Environment (.venv)",
            status="PASS" if venv_matches else ("WARNING" if in_venv else "FAILED"),
            required=True,
            detected_version="active" if in_venv else "inactive",
            expected_version="active (.venv)",
            message="Running inside project .venv." if venv_matches else "Not running inside project .venv.",
            remediation=None if venv_matches else r"Run using .\.venv\Scripts\python.exe",
        )
    )

    # 5. Standard library
    missing_std = [m for m in STDLIB_MODULES if importlib.util.find_spec(m) is None]
    checks.append(
        EnvironmentCheck(
            identifier="stdlib",
            display_name="Standard Library Modules",
            status="PASS" if not missing_std else "FAILED",
            required=True,
            message="All required stdlib modules available." if not missing_std else f"Missing: {', '.join(missing_std)}",
        )
    )

    # 6. Runtime dependencies: psutil, pycaw, comtypes
    psutil_ver = _pkg_version("psutil")
    checks.append(
        EnvironmentCheck(
            identifier="pkg_psutil",
            display_name="psutil (Runtime)",
            status="PASS" if psutil_ver else "FAILED",
            required=True,
            detected_version=psutil_ver,
            message=f"psutil {psutil_ver} installed." if psutil_ver else "psutil is not installed.",
            remediation=None if psutil_ver else "Install base dependencies: pip install -r requirements/base.txt",
        )
    )
    pycaw_ver = _pkg_version("pycaw")
    comtypes_ver = _pkg_version("comtypes")
    checks.append(
        EnvironmentCheck(
            identifier="pkg_pycaw",
            display_name="pycaw & comtypes (Audio Runtime)",
            status="PASS" if (pycaw_ver and comtypes_ver) else "WARNING",
            required=False,
            detected_version=pycaw_ver,
            message=(
                f"pycaw {pycaw_ver} (comtypes {comtypes_ver}) installed."
                if (pycaw_ver and comtypes_ver)
                else "pycaw/comtypes not installed; system audio controls unavailable."
            ),
            remediation=None if (pycaw_ver and comtypes_ver) else "Install pycaw: pip install -r requirements/base.txt",
        )
    )
    pw_ver = _pkg_version("playwright")
    greenlet_ver = _pkg_version("greenlet")
    checks.append(
        EnvironmentCheck(
            identifier="pkg_playwright",
            display_name="playwright & greenlet (Browser Runtime)",
            status="PASS" if (pw_ver and greenlet_ver) else "WARNING",
            required=False,
            detected_version=pw_ver,
            message=(
                f"playwright {pw_ver} (greenlet {greenlet_ver}) installed; uses installed Chrome/Edge channels."
                if (pw_ver and greenlet_ver)
                else "playwright not installed; managed browser automation unavailable."
            ),
            remediation=None if (pw_ver and greenlet_ver) else "Install runtime dependencies: pip install -r requirements/base.txt",
        )
    )

    # 7. Development dependencies (optional unless --development)
    if development:
        for pkg in ("pytest", "ruff"):
            ver = _pkg_version(pkg)
            checks.append(
                EnvironmentCheck(
                    identifier=f"pkg_{pkg}",
                    display_name=f"{pkg} (Development)",
                    status="PASS" if ver else "FAILED",
                    required=True,
                    detected_version=ver,
                    message=f"{pkg} {ver} installed." if ver else f"{pkg} is not installed.",
                    remediation=None if ver else "Install dev dependencies: pip install -r requirements/development.txt",
                )
            )

    # 8. Tkinter
    checks.append(_check_tkinter(run_smoke=tkinter_smoke))

    # 9. Project structure
    missing_files = [f for f in REQUIRED_PROJECT_FILES if not (root / f).is_file()]
    checks.append(
        EnvironmentCheck(
            identifier="project_structure",
            display_name="Project Structure",
            status="PASS" if not missing_files else "FAILED",
            required=True,
            message="All required foundation files present." if not missing_files else f"Missing: {', '.join(missing_files)}",
        )
    )

    # 10. Part 1.1 Hardware Audit importability
    try:
        importlib.import_module("diagnostics.audit")
        audit_ok = True
        audit_msg = "diagnostics.audit importable."
    except Exception as exc:  # noqa: BLE001
        audit_ok = False
        audit_msg = f"Failed to import diagnostics.audit: {exc}"
    checks.append(
        EnvironmentCheck(
            identifier="hardware_audit",
            display_name="Part 1.1 Hardware Audit",
            status="PASS" if audit_ok else "FAILED",
            required=True,
            message=audit_msg,
        )
    )

    for c in checks:
        if c.status == "WARNING":
            warnings.append(c.message)
        elif c.status == "FAILED" and c.required:
            errors.append(c.message)

    if not errors:
        readiness = "development_ready" if development else "runtime_ready_foundation"
    elif not py_ok or not arch_ok:
        readiness = "unsupported_interpreter"
    else:
        readiness = "incomplete_setup"

    return EnvironmentReport(
        schema_version="1.0",
        project_name=APP_NAME,
        project_version=VERSION,
        timestamp=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        platform={"os": os_name, "arch": os_arch},
        python={"version": py_ver_str, "bits": py_bits},
        virtual_environment={"in_venv": in_venv, "matches_project_venv": venv_matches},
        checks=checks,
        warnings=warnings,
        errors=errors,
        readiness=readiness,
    )


def format_report_text(report: EnvironmentReport) -> str:
    lines = [
        "==============================================",
        "      JARVIS LITE - ENVIRONMENT VERIFY",
        f"        {report.project_name} | {report.project_version}",
        "==============================================",
        f"Readiness : {report.readiness}",
        "",
    ]
    for c in report.checks:
        tag = f"[{c.status}]"
        ver = f" ({c.detected_version})" if c.detected_version else ""
        lines.append(f"  {tag:<10} {c.display_name}{ver}: {c.message}")
        if c.remediation and c.status in {"FAILED", "WARNING"}:
            lines.append(f"             -> {c.remediation}")
    lines.append("==============================================")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m scripts.verify_environment",
        description="Verify JARVIS Lite Python environment and foundation readiness.",
    )
    parser.add_argument("--json", action="store_true", help="Output machine-readable JSON only.")
    parser.add_argument("--development", action="store_true", help="Also require dev tools (pytest, ruff).")
    parser.add_argument("--tkinter-smoke", action="store_true", help="Run minimal Tkinter root window smoke test.")
    parser.add_argument("--no-color", action="store_true", help="Disable ANSI colors.")
    args = parser.parse_args(argv)

    try:
        report = run_environment_verification(
            project_root=Path.cwd(),
            development=args.development,
            tkinter_smoke=args.tkinter_smoke,
        )
        if args.json:
            print(report.to_json())
        else:
            print(format_report_text(report))
        return 1 if report.errors else 0
    except Exception as exc:  # noqa: BLE001
        print(f"Verification error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
