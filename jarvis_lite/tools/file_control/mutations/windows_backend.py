"""Windows-verified exclusive creation and no-replacement rename filesystem primitives."""

from __future__ import annotations

import ctypes
import errno
import os
import platform
from ctypes import wintypes
from pathlib import Path

from jarvis_lite.tools.file_control.mutations.errors import FileMutationError

_WIN_SHARING_OR_LOCK_ERRORS = {32, 33}
_WIN_EXISTS_ERRORS = {80, 183}
_WIN_NOT_FOUND_ERRORS = {2, 3}
_WIN_WRITE_PROTECT_ERRORS = {19}
_WIN_DISK_FULL_ERRORS = {112, 39}
_WIN_ACCESS_DENIED_ERRORS = {5}


def _map_os_error(
    exc: OSError,
    *,
    operation_label: str,
    side_effect_possible: bool = False,
) -> FileMutationError:
    winerr = getattr(exc, "winerror", None)
    err_no = getattr(exc, "errno", None)

    if isinstance(exc, FileExistsError) or winerr in _WIN_EXISTS_ERRORS or err_no == errno.EEXIST:
        return FileMutationError(
            "DESTINATION_ALREADY_EXISTS",
            f"Destination already exists during {operation_label}; existing entry was preserved.",
            side_effect_possible=side_effect_possible,
        )
    if isinstance(exc, FileNotFoundError) or winerr in _WIN_NOT_FOUND_ERRORS or err_no == errno.ENOENT:
        return FileMutationError(
            "SOURCE_NOT_FOUND" if "rename" in operation_label else "PARENT_DIRECTORY_NOT_FOUND",
            f"Required path missing during {operation_label}.",
            side_effect_possible=side_effect_possible,
        )
    if winerr in _WIN_SHARING_OR_LOCK_ERRORS:
        return FileMutationError(
            "FILE_SHARING_VIOLATION",
            f"Target appears to be locked or in use by another process during {operation_label} (WinError {winerr}).",
            side_effect_possible=side_effect_possible,
        )
    if winerr in _WIN_WRITE_PROTECT_ERRORS or err_no == errno.EROFS:
        return FileMutationError(
            "FILESYSTEM_READ_ONLY",
            f"Target storage volume is read-only during {operation_label}.",
            side_effect_possible=side_effect_possible,
        )
    if winerr in _WIN_DISK_FULL_ERRORS or err_no == errno.ENOSPC:
        return FileMutationError(
            "STORAGE_INSUFFICIENT",
            f"Insufficient disk space during {operation_label}.",
            side_effect_possible=side_effect_possible,
        )
    if isinstance(exc, PermissionError) or winerr in _WIN_ACCESS_DENIED_ERRORS or err_no in {errno.EACCES, errno.EPERM}:
        return FileMutationError(
            "FILE_WRITE_PERMISSION_DENIED",
            f"Operating system denied write access during {operation_label} (do not elevate privileges).",
            side_effect_possible=side_effect_possible,
        )
    return FileMutationError(
        "MUTATION_UNVERIFIED",
        f"Filesystem operation failed during {operation_label}: {type(exc).__name__}.",
        side_effect_possible=side_effect_possible,
    )


def safe_mkdir_exclusive(destination: Path) -> None:
    """Create a single directory exclusively without recursive parent creation or overwriting."""
    try:
        os.mkdir(destination)
    except OSError as exc:
        raise _map_os_error(exc, operation_label="folder creation") from exc


def safe_create_empty_file_exclusive(destination: Path) -> None:
    """Create an empty new file atomically via exclusive open ('xb'); never truncates or overwrites."""
    try:
        with open(destination, "xb"):
            pass
    except OSError as exc:
        raise _map_os_error(exc, operation_label="exclusive file creation") from exc


def safe_rename_no_replace(source: Path, destination: Path) -> None:
    """Rename within same parent directory using Windows MoveFileExW with dwFlags=0 (no replacement, no cross-volume)."""
    if platform.system() != "Windows":
        raise FileMutationError(
            "INTERNAL_ERROR",
            "Windows MoveFileExW rename backend is only supported on Windows.",
        )

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    move_fn = kernel32.MoveFileExW
    move_fn.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD]
    move_fn.restype = wintypes.BOOL

    # dwFlags = 0 guarantees neither MOVEFILE_REPLACE_EXISTING (0x1) nor MOVEFILE_COPY_ALLOWED (0x2) is used.
    ok = bool(move_fn(str(source), str(destination), 0))
    if not ok:
        err_code = ctypes.get_last_error()
        os_exc = ctypes.WinError(err_code)
        raise _map_os_error(os_exc, operation_label="no-replace rename") from os_exc
