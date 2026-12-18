"""Reparse-point, symlink, directory junction, and cloud-placeholder safety inspection."""

from __future__ import annotations

import os
import stat
from dataclasses import dataclass
from pathlib import Path

FILE_ATTRIBUTE_READONLY = 0x00000001
FILE_ATTRIBUTE_HIDDEN = 0x00000002
FILE_ATTRIBUTE_SYSTEM = 0x00000004
FILE_ATTRIBUTE_REPARSE_POINT = 0x00000400
FILE_ATTRIBUTE_OFFLINE = 0x00001000
FILE_ATTRIBUTE_RECALL_ON_OPEN = 0x00040000
FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS = 0x00400000

_CLOUD_RECALL_MASK = (
    FILE_ATTRIBUTE_OFFLINE
    | FILE_ATTRIBUTE_RECALL_ON_OPEN
    | FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS
)


@dataclass(frozen=True)
class EntrySafetyReport:
    """Result of non-following stat inspection for symlinks, junctions, and cloud files."""

    exists: bool
    is_symlink: bool
    is_reparse_point: bool
    is_cloud_placeholder: bool
    is_system: bool
    is_hidden: bool
    is_read_only: bool
    file_attributes: int = 0
    error: str | None = None

    @property
    def is_reparse_or_symlink(self) -> bool:
        return self.is_symlink or self.is_reparse_point


def inspect_stat_safety(st: os.stat_result | None, *, exists: bool = True) -> EntrySafetyReport:
    """Inspect a non-followed os.stat_result (from os.lstat or scandir.stat(follow_symlinks=False))."""
    if st is None or not exists:
        return EntrySafetyReport(
            exists=False,
            is_symlink=False,
            is_reparse_point=False,
            is_cloud_placeholder=False,
            is_system=False,
            is_hidden=False,
            is_read_only=False,
        )

    is_symlink = stat.S_ISLNK(st.st_mode)
    attrs = int(getattr(st, "st_file_attributes", 0) or 0)
    reparse_tag = int(getattr(st, "st_reparse_tag", 0) or 0)

    is_reparse = bool(attrs & FILE_ATTRIBUTE_REPARSE_POINT) or reparse_tag != 0
    # Cloud placeholders (OneDrive Files On-Demand) may carry IO_REPARSE_TAG_CLOUD_* or OFFLINE/RECALL attributes.
    is_cloud = bool(attrs & _CLOUD_RECALL_MASK)
    # Windows cloud placeholder reparse tags are 0x9000*..0x9000F01A (e.g., 0x9000001A, 0x9000101A, 0x9000201A, etc.)
    if (reparse_tag & 0xFFFF0000) == 0x90000000:
        is_cloud = True

    return EntrySafetyReport(
        exists=True,
        is_symlink=is_symlink,
        is_reparse_point=is_reparse,
        is_cloud_placeholder=is_cloud,
        is_system=bool(attrs & FILE_ATTRIBUTE_SYSTEM),
        is_hidden=bool(attrs & FILE_ATTRIBUTE_HIDDEN),
        is_read_only=bool(attrs & FILE_ATTRIBUTE_READONLY) or not bool(st.st_mode & 0o200),
        file_attributes=attrs,
    )


def inspect_path_reparse_state(path: Path, *, stat_result: os.stat_result | None = None) -> EntrySafetyReport:
    """Inspect path via os.lstat (never following symlinks)."""
    if stat_result is not None:
        return inspect_stat_safety(stat_result, exists=True)
    try:
        st = os.lstat(path)
        return inspect_stat_safety(st, exists=True)
    except OSError as exc:
        return EntrySafetyReport(
            exists=False,
            is_symlink=False,
            is_reparse_point=False,
            is_cloud_placeholder=False,
            is_system=False,
            is_hidden=False,
            is_read_only=False,
            error=str(exc),
        )


def inspect_scandir_entry(entry: os.DirEntry[str]) -> tuple[EntrySafetyReport, os.stat_result | None]:
    """Inspect an os.DirEntry using non-following calls to catch junctions and cloud placeholders."""
    try:
        if entry.is_symlink():
            st = entry.stat(follow_symlinks=False)
            return inspect_stat_safety(st, exists=True), st
    except OSError as exc:
        return EntrySafetyReport(False, False, False, False, False, False, False, error=str(exc)), None

    try:
        st = entry.stat(follow_symlinks=False)
        return inspect_stat_safety(st, exists=True), st
    except OSError as exc:
        return EntrySafetyReport(False, False, False, False, False, False, False, error=str(exc)), None


def has_reparse_ancestor(target: Path, *, stop_at: Path | None = None) -> tuple[bool, Path | None]:
    """Check whether target or any directory between stop_at (inclusive) and target is a symlink/reparse point."""
    cur = Path(os.path.abspath(str(target)))
    stop_norm = os.path.normcase(os.path.abspath(str(stop_at))) if stop_at is not None else None

    chain: list[Path] = []
    while True:
        chain.append(cur)
        cur_norm = os.path.normcase(str(cur))
        if stop_norm is not None and cur_norm == stop_norm:
            break
        if cur.parent == cur:
            break
        cur = cur.parent

    for node in reversed(chain):
        rep = inspect_path_reparse_state(node)
        if rep.exists and rep.is_reparse_or_symlink:
            return True, node
    return False, None
