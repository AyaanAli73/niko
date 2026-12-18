"""Windows Known Folder discovery via SHGetKnownFolderPath with strict fallback isolation."""

from __future__ import annotations

import ctypes
import os
import platform
import uuid
from collections.abc import Callable
from ctypes import wintypes
from pathlib import Path

from jarvis_lite.tools.file_control.models import KnownFolderDiscovery, RootSource
from jarvis_lite.tools.file_control.reparse_guard import inspect_path_reparse_state

KNOWN_FOLDER_GUIDS: dict[str, tuple[str, str]] = {
    "desktop": ("Desktop", "B4BFCC3A-DB2C-424C-B029-7FE99A87C641"),
    "documents": ("Documents", "FDD39AD0-238F-46AF-ADB4-6C85480369C7"),
    "downloads": ("Downloads", "374DE290-123F-4565-9164-39C4925E467B"),
}

_KF_FLAG_DONT_VERIFY = 0x00004000


class _GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", wintypes.DWORD),
        ("Data2", wintypes.WORD),
        ("Data3", wintypes.WORD),
        ("Data4", ctypes.c_ubyte * 8),
    ]

    @classmethod
    def from_uuid_str(cls, value: str) -> "_GUID":
        u = uuid.UUID(value)
        raw = u.bytes_le
        d1 = int.from_bytes(raw[0:4], "little")
        d2 = int.from_bytes(raw[4:6], "little")
        d3 = int.from_bytes(raw[6:8], "little")
        d4 = (ctypes.c_ubyte * 8)(*raw[8:16])
        return cls(Data1=d1, Data2=d2, Data3=d3, Data4=d4)


def _sh_get_known_folder_path(guid_str: str) -> str | None:
    """Resolve a Windows Known Folder path without creating missing folders."""
    if platform.system() != "Windows":
        return None
    try:
        shell32 = ctypes.windll.shell32
        ole32 = ctypes.windll.ole32
        folder_guid = _GUID.from_uuid_str(guid_str)
        out_ptr = ctypes.c_wchar_p()
        shell32.SHGetKnownFolderPath.argtypes = [
            ctypes.POINTER(_GUID),
            wintypes.DWORD,
            wintypes.HANDLE,
            ctypes.POINTER(ctypes.c_wchar_p),
        ]
        shell32.SHGetKnownFolderPath.restype = ctypes.c_long
        ole32.CoTaskMemFree.argtypes = [ctypes.c_void_p]
        ole32.CoTaskMemFree.restype = None

        hr = shell32.SHGetKnownFolderPath(
            ctypes.byref(folder_guid),
            _KF_FLAG_DONT_VERIFY,
            None,
            ctypes.byref(out_ptr),
        )
        if hr != 0:
            return None
        raw = out_ptr.value
        if out_ptr.value is not None:
            # Retrieve void* pointer address properly before CoTaskMemFree
            void_ptr = ctypes.cast(out_ptr, ctypes.c_void_p).value
            if void_ptr:
                ole32.CoTaskMemFree(void_ptr)
        return str(raw) if raw else None
    except (AttributeError, OSError, ValueError):
        return None


def _inspect_discovered_dir(path: Path) -> tuple[bool, bool, bool]:
    """Return (exists, is_directory, is_reparse_point) without following symlinks."""
    try:
        st = os.lstat(path)
    except OSError:
        return False, False, False
    import stat

    is_dir = stat.S_ISDIR(st.st_mode)
    rep = inspect_path_reparse_state(path, stat_result=st)
    return True, is_dir, rep.is_reparse_or_symlink


def discover_known_folder(
    root_id: str,
    *,
    resolver_fn: Callable[[str], str | None] | None = None,
    home_dir: Path | None = None,
) -> KnownFolderDiscovery:
    """Discover a Windows Known Folder path (never auto-approves access)."""
    key = root_id.strip().lower()
    if key not in KNOWN_FOLDER_GUIDS:
        raise ValueError(f"Unsupported known folder id: {root_id}")
    display_name, guid_str = KNOWN_FOLDER_GUIDS[key]

    fn = resolver_fn or _sh_get_known_folder_path
    resolved_str = fn(guid_str)
    if resolved_str:
        p = Path(resolved_str)
        exists, is_dir, is_rep = _inspect_discovered_dir(p)
        return KnownFolderDiscovery(
            root_id=key,
            display_name=display_name,
            raw_path=resolved_str,
            resolved_path=p,
            source=RootSource.WINDOWS_KNOWN_FOLDER,
            exists=exists,
            is_directory=is_dir,
            is_reparse_point=is_rep,
        )

    # Conservative fallback marked strictly as unverified (does NOT create folder)
    base_home = home_dir or Path.home()
    fallback_path = base_home / display_name
    exists, is_dir, is_rep = _inspect_discovered_dir(fallback_path)
    return KnownFolderDiscovery(
        root_id=key,
        display_name=display_name,
        raw_path=str(fallback_path),
        resolved_path=fallback_path,
        source=RootSource.UNVERIFIED_FALLBACK,
        exists=exists,
        is_directory=is_dir,
        is_reparse_point=is_rep,
        error="SHGetKnownFolderPath unavailable or failed; using unverified fallback path.",
    )


def discover_all_known_folders(
    *,
    resolver_fn: Callable[[str], str | None] | None = None,
    home_dir: Path | None = None,
) -> dict[str, KnownFolderDiscovery]:
    """Discover Desktop, Documents, and Downloads without side effects."""
    return {
        rid: discover_known_folder(rid, resolver_fn=resolver_fn, home_dir=home_dir)
        for rid in ("desktop", "documents", "downloads")
    }
