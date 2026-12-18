"""Safe Windows document launching (ShellExecuteExW open verb or separated explicit viewer args)."""

from __future__ import annotations

import ctypes
import platform
import subprocess
from collections.abc import Callable
from ctypes import wintypes
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from jarvis_lite.tools.application_registry.windows.launch_methods import (
    _DETACHED_FLAGS,
    _safe_launch_env,
)
from jarvis_lite.tools.document_control.errors import DocumentControlError
from jarvis_lite.tools.document_control.models import DocumentTarget, ViewerResolution

SEE_MASK_NOCLOSEPROCESS = 0x00000040
SEE_MASK_FLAG_NO_UI = 0x00000400
SW_SHOWNORMAL = 1


class _SHELLEXECUTEINFOW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("fMask", wintypes.ULONG),
        ("hwnd", wintypes.HWND),
        ("lpVerb", wintypes.LPCWSTR),
        ("lpFile", wintypes.LPCWSTR),
        ("lpParameters", wintypes.LPCWSTR),
        ("lpDirectory", wintypes.LPCWSTR),
        ("nShow", ctypes.c_int),
        ("hInstApp", wintypes.HINSTANCE),
        ("lpIDList", ctypes.c_void_p),
        ("lpClass", wintypes.LPCWSTR),
        ("hkeyClass", wintypes.HKEY),
        ("dwHotKey", wintypes.DWORD),
        ("hIconOrMonitor", wintypes.HANDLE),
        ("hProcess", wintypes.HANDLE),
    ]


@dataclass(frozen=True)
class RawLaunchResult:
    accepted: bool
    spawned_pid: int | None
    process_handle_returned: bool
    error_code: str | None = None
    message: str = ""


def _shellexecute_open_document(doc_path: Path, parent_dir: Path) -> RawLaunchResult:
    """Invoke Windows ShellExecuteExW exclusively with fixed verb='open' and close owned handles."""
    if platform.system() != "Windows":
        return RawLaunchResult(False, None, False, "DOCUMENT_OPEN_FAILED", "Document activation requires Windows.")

    ole32 = ctypes.windll.ole32
    shell32 = ctypes.windll.shell32
    kernel32 = ctypes.windll.kernel32

    # COINIT_APARTMENTTHREADED (0x2) | COINIT_DISABLE_OLE1DDE (0x4)
    hr_co = ole32.CoInitializeEx(None, 0x2 | 0x4)
    did_co_init = hr_co in (0, 1)  # S_OK or S_FALSE

    try:
        shell32.ShellExecuteExW.argtypes = [ctypes.POINTER(_SHELLEXECUTEINFOW)]
        shell32.ShellExecuteExW.restype = wintypes.BOOL
        kernel32.GetProcessId.argtypes = [wintypes.HANDLE]
        kernel32.GetProcessId.restype = wintypes.DWORD
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel32.CloseHandle.restype = wintypes.BOOL

        sei = _SHELLEXECUTEINFOW()
        sei.cbSize = ctypes.sizeof(_SHELLEXECUTEINFOW)
        sei.fMask = SEE_MASK_NOCLOSEPROCESS
        sei.hwnd = None
        sei.lpVerb = "open"
        sei.lpFile = str(doc_path)
        sei.lpParameters = None
        sei.lpDirectory = str(parent_dir)
        sei.nShow = SW_SHOWNORMAL

        ok = bool(shell32.ShellExecuteExW(ctypes.byref(sei)))
        if not ok:
            err_win = ctypes.get_last_error() or kernel32.GetLastError()
            return RawLaunchResult(
                accepted=False,
                spawned_pid=None,
                process_handle_returned=False,
                error_code="DOCUMENT_OPEN_FAILED",
                message=f"ShellExecuteExW rejected document activation (Win32 error={err_win}).",
            )

        pid: int | None = None
        has_handle = False
        if sei.hProcess:
            has_handle = True
            raw_pid = int(kernel32.GetProcessId(sei.hProcess))
            if raw_pid > 0:
                pid = raw_pid
            kernel32.CloseHandle(sei.hProcess)

        return RawLaunchResult(
            accepted=True,
            spawned_pid=pid,
            process_handle_returned=has_handle,
            message="Windows ShellExecuteExW accepted document activation.",
        )
    except OSError as exc:
        return RawLaunchResult(False, None, False, "DOCUMENT_OPEN_FAILED", f"ShellExecuteExW failed: {exc}")
    finally:
        if did_co_init:
            try:
                ole32.CoUninitialize()
            except Exception:  # noqa: BLE001
                pass


def _popen_approved_viewer(viewer_exe: Path, doc_path: Path) -> RawLaunchResult:
    """Spawn approved GUI viewer passing document path strictly as separate argv element (never shell=True)."""
    if not viewer_exe.is_file():
        return RawLaunchResult(False, None, False, "VIEWER_NOT_AVAILABLE", f"Viewer '{viewer_exe.name}' not found.")

    args = [str(viewer_exe), str(doc_path)]
    try:
        proc = subprocess.Popen(
            args,
            cwd=str(doc_path.parent),
            env=_safe_launch_env(),
            shell=False,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=_DETACHED_FLAGS,
            close_fds=True,
        )
        return RawLaunchResult(
            accepted=True,
            spawned_pid=int(proc.pid),
            process_handle_returned=True,
            message=f"Viewer '{viewer_exe.name}' started safely.",
        )
    except PermissionError as exc:
        return RawLaunchResult(False, None, False, "DOCUMENT_OPEN_PERMISSION_DENIED", f"Permission denied: {exc}")
    except OSError as exc:
        return RawLaunchResult(False, None, False, "DOCUMENT_OPEN_FAILED", f"Failed to launch viewer: {exc}")


class SafeDocumentLauncher:
    """Executes dry-run checks, registered activation, or explicit viewer launches safely."""

    def __init__(
        self,
        *,
        shellexec_fn: Callable[[Path, Path], RawLaunchResult] | None = None,
        popen_fn: Callable[[Path, Path], RawLaunchResult] | None = None,
    ) -> None:
        self._shellexec = shellexec_fn or _shellexecute_open_document
        self._popen = popen_fn or _popen_approved_viewer

    def launch(
        self,
        *,
        target: DocumentTarget,
        viewer: ViewerResolution,
        cancel_token: Any = None,
    ) -> RawLaunchResult:
        if cancel_token is not None and cancel_token.is_set():
            raise DocumentControlError("CANCELLED", "Document open cancelled before activation.")

        # Confirm validated target hasn't vanished right before launching
        if not target.resolved_target_path.is_file():
            raise DocumentControlError(
                "DOCUMENT_REFERENCE_STALE",
                f"Document '{target.relative_path}' disappeared before opening.",
            )

        if viewer.mode == "explicit_viewer" and viewer.executable_path is not None:
            return self._popen(viewer.executable_path, target.resolved_target_path)

        return self._shellexec(target.resolved_target_path, target.resolved_parent_path)
