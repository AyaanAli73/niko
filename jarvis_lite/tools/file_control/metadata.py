"""Read-only filesystem metadata extraction from non-followed stat records."""

from __future__ import annotations

import os
import stat
from datetime import datetime, timezone
from pathlib import Path

from jarvis_lite.tools.file_control.models import FileSearchMatch
from jarvis_lite.tools.file_control.reparse_guard import EntrySafetyReport, inspect_stat_safety


def _ts_to_utc_iso(ts: float | None) -> str | None:
    if ts is None:
        return None
    try:
        return datetime.fromtimestamp(ts, tz=timezone.utc).isoformat(timespec="seconds")
    except (OSError, OverflowError, ValueError):
        return None


def extract_entry_metadata(
    *,
    path: Path,
    root_id: str,
    root_path: Path,
    st: os.stat_result,
    safety: EntrySafetyReport | None = None,
    depth: int = 0,
    index: int = 0,
) -> FileSearchMatch:
    """Build a structured FileSearchMatch purely from os.lstat / scandir metadata (never reads contents)."""
    rep = safety or inspect_stat_safety(st, exists=True)
    is_dir = stat.S_ISDIR(st.st_mode)
    entry_type = "directory" if is_dir else "file"

    name = path.name
    extension = "" if is_dir else Path(name).suffix.lower()
    size_bytes = None if is_dir else int(st.st_size)

    mtime = float(st.st_mtime) if getattr(st, "st_mtime", None) is not None else None
    birthtime = getattr(st, "st_birthtime", None)
    if birthtime is not None:
        ctime_val = float(birthtime)
        ctime_note = None
    else:
        ctime_val = float(st.st_ctime) if getattr(st, "st_ctime", None) is not None else None
        ctime_note = "Filesystem birthtime unavailable; reported st_ctime (metadata-change time)."

    try:
        rel_path = os.path.relpath(os.path.abspath(str(path)), os.path.abspath(str(root_path)))
    except ValueError:
        rel_path = name
    if rel_path == ".":
        rel_path = ""

    return FileSearchMatch(
        index=index,
        name=name,
        extension=extension,
        root_id=root_id,
        relative_path=rel_path,
        full_path=os.path.abspath(str(path)),
        entry_type=entry_type,
        size_bytes=size_bytes,
        created_at_utc=_ts_to_utc_iso(ctime_val),
        modified_at_utc=_ts_to_utc_iso(mtime),
        created_timestamp=ctime_val,
        modified_timestamp=mtime,
        depth=depth,
        read_only=rep.is_read_only,
        hidden=rep.is_hidden,
        created_time_note=ctime_note,
    )
