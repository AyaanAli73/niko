"""Approved Windows process launch and activation methods (never shell=True)."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

from jarvis_lite.tools.application_registry.errors import ApplicationLaunchError
from jarvis_lite.tools.application_registry.models import LaunchMethod

_DETACHED_FLAGS = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(
    subprocess, "CREATE_NEW_PROCESS_GROUP", 0
)


def _safe_launch_env() -> dict[str, str]:
    """Build a minimal safe environment mapping for launching GUI applications."""
    keep = (
        "SystemRoot",
        "SYSTEMDRIVE",
        "WINDIR",
        "ProgramFiles",
        "ProgramFiles(x86)",
        "ProgramW6432",
        "CommonProgramFiles",
        "LocalAppData",
        "AppData",
        "UserProfile",
        "TEMP",
        "TMP",
        "PATH",
        "ComSpec",
    )
    return {k: os.environ[k] for k in keep if k in os.environ}


def launch_approved_target(
    *,
    launch_method: LaunchMethod,
    executable_path: Path | None = None,
    default_arguments: tuple[str, ...] = (),
    broker_target_uri: str | None = None,
    packaged_aumid: str | None = None,
) -> int | None:
    """Launch an approved Windows target with shell=False and return spawned PID."""
    args: list[str]
    cwd: Path

    if launch_method == LaunchMethod.DIRECT_EXECUTABLE:
        if executable_path is None:
            raise ApplicationLaunchError("Missing executable path for direct launch.", "MISSING_TARGET")
        args = [str(executable_path), *default_arguments]
        cwd = executable_path.parent
    elif launch_method == LaunchMethod.FIXED_WINDOWS_BROKER:
        if executable_path is None or not broker_target_uri:
            raise ApplicationLaunchError("Missing broker executable or URI.", "MISSING_BROKER_TARGET")
        args = [str(executable_path), broker_target_uri]
        cwd = executable_path.parent
    elif launch_method == LaunchMethod.PACKAGED_APP_ACTIVATION:
        if executable_path is None or not packaged_aumid:
            raise ApplicationLaunchError("Missing explorer broker or AUMID.", "MISSING_AUMID")
        args = [str(executable_path), f"shell:AppsFolder\\{packaged_aumid}"]
        cwd = executable_path.parent
    else:
        raise ApplicationLaunchError(f"Unsupported launch method: {launch_method}", "UNSUPPORTED_LAUNCH_METHOD")

    try:
        proc = subprocess.Popen(
            args,
            cwd=str(cwd),
            env=_safe_launch_env(),
            shell=False,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=_DETACHED_FLAGS,
            close_fds=True,
        )
        return int(proc.pid)
    except PermissionError as exc:
        raise ApplicationLaunchError(f"Permission denied launching application: {exc}", "PERMISSION_DENIED") from exc
    except OSError as exc:
        raise ApplicationLaunchError(f"Failed to start process: {exc}", "PROCESS_START_FAILED") from exc
