"""Validated size, type, extension, and timezone-aware modification-date filters."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone

from jarvis_lite.tools.file_control.errors import FileControlError
from jarvis_lite.tools.file_control.file_types import (
    normalize_extension,
    resolve_file_type_extensions,
)
from jarvis_lite.tools.file_control.filename_matcher import (
    matches_filename,
    validate_filename_query,
)
from jarvis_lite.tools.file_control.models import (
    EntryTypeFilter,
    FileSearchMatch,
    FileSearchRequest,
    MatchMode,
)

_SIZE_UNIT_RE = re.compile(
    r"^\s*(\d+(?:\.\d+)?)\s*(b|bytes?|kb|mb|gb|kib|mib|gib)?\s*$",
    re.IGNORECASE,
)
_LAST_DAYS_RE = re.compile(r"^(?:last|past)\s+(\d+)\s+days?$", re.IGNORECASE)

_UNIT_MULTIPLIERS: dict[str, int] = {
    "b": 1,
    "byte": 1,
    "bytes": 1,
    "kb": 1000,
    "mb": 1000**2,
    "gb": 1000**3,
    "kib": 1024,
    "mib": 1024**2,
    "gib": 1024**3,
}


def parse_human_size_bytes(raw_size: str | int | float) -> int:
    """Parse byte integer or human size ('10 MB', '512 KiB') accurately distinguishing decimal vs binary."""
    if isinstance(raw_size, bool):
        raise FileControlError("INVALID_SEARCH_FILTER", "Size filter cannot be boolean.")
    if isinstance(raw_size, (int, float)):
        val = int(raw_size)
        if val < 0:
            raise FileControlError("INVALID_SEARCH_FILTER", "File size filter cannot be negative.")
        return val
    m = _SIZE_UNIT_RE.match(str(raw_size))
    if not m:
        raise FileControlError("INVALID_SEARCH_FILTER", f"Invalid file size specification '{raw_size}'.")
    num = float(m.group(1))
    unit = (m.group(2) or "b").lower()
    mult = _UNIT_MULTIPLIERS[unit]
    return int(num * mult)


def _parse_iso_boundary(raw_val: str, *, is_upper_bound: bool, now_local: datetime) -> float:
    text = raw_val.strip()
    if not text:
        raise FileControlError("INVALID_SEARCH_FILTER", "Date filter string cannot be empty.")
    try:
        # Date-only string YYYY-MM-DD uses local OS timezone day boundaries
        if len(text) == 10 and text[4] == "-" and text[7] == "-":
            d = date.fromisoformat(text)
            tz = now_local.tzinfo or timezone.utc
            dt = datetime.combine(
                d,
                time(23, 59, 59, 999999) if is_upper_bound else time(0, 0, 0),
                tzinfo=tz,
            )
            return dt.timestamp()
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=now_local.tzinfo or timezone.utc)
        return dt.timestamp()
    except ValueError as exc:
        raise FileControlError(
            "INVALID_SEARCH_FILTER",
            f"Invalid ISO date/datetime filter '{raw_val}'. Expected YYYY-MM-DD or ISO-8601 timestamp.",
        ) from exc


def resolve_modified_window(
    window: str,
    *,
    now_local: datetime | None = None,
) -> tuple[float, float | None]:
    """Convert 'today', 'yesterday', or 'last N days' into UTC timestamps in local OS timezone."""
    ref = now_local or datetime.now().astimezone()
    tz = ref.tzinfo or timezone.utc
    low = " ".join(window.strip().lower().split())

    if low in {"today", "aaj", "आज"}:
        start = datetime.combine(ref.date(), time.min, tzinfo=tz)
        return start.timestamp(), None

    if low in {"yesterday", "kal", "कल"}:
        yday = ref.date() - timedelta(days=1)
        start = datetime.combine(yday, time.min, tzinfo=tz)
        end = datetime.combine(yday, time(23, 59, 59, 999999), tzinfo=tz)
        return start.timestamp(), end.timestamp()

    m_days = _LAST_DAYS_RE.match(low)
    if m_days:
        days = int(m_days.group(1))
        if days < 1 or days > 36500:
            raise FileControlError("INVALID_SEARCH_FILTER", "Day window must be between 1 and 36500 days.")
        start = ref - timedelta(days=days)
        return start.timestamp(), None

    raise FileControlError(
        "INVALID_SEARCH_FILTER",
        f"Unsupported modified_window '{window}'. Use 'today', 'yesterday', or 'last N days'.",
    )


@dataclass(frozen=True)
class CompiledSearchFilters:
    """Pre-validated, immutable search filter specification."""

    query: str | None
    match_mode: MatchMode
    allowed_extensions: frozenset[str] | None
    entry_type: EntryTypeFilter
    min_size_bytes: int | None
    max_size_bytes: int | None
    modified_after_ts: float | None
    modified_before_ts: float | None

    def matches_entry(self, entry_name: str, is_dir: bool) -> bool:
        """Fast pre-check before building full metadata when walking directories."""
        if self.entry_type == EntryTypeFilter.FILE and is_dir:
            return False
        if self.entry_type == EntryTypeFilter.DIRECTORY and not is_dir:
            return False
        if self.allowed_extensions is not None:
            # Directories do not match file-extension/file-type filters
            if is_dir:
                return False
            ext = (f".{entry_name.rsplit('.', 1)[1].lower()}" if "." in entry_name else "")
            if ext not in self.allowed_extensions:
                return False
        if not matches_filename(entry_name, self.query, self.match_mode):
            return False
        return True

    def matches_metadata(self, item: FileSearchMatch) -> bool:
        """Full post-metadata check (size and timestamp bounds)."""
        if self.min_size_bytes is not None or self.max_size_bytes is not None:
            if item.entry_type == "directory" or item.size_bytes is None:
                return False
            if self.min_size_bytes is not None and item.size_bytes < self.min_size_bytes:
                return False
            if self.max_size_bytes is not None and item.size_bytes > self.max_size_bytes:
                return False

        if self.modified_after_ts is not None or self.modified_before_ts is not None:
            if item.modified_timestamp is None:
                return False
            if self.modified_after_ts is not None and item.modified_timestamp < self.modified_after_ts:
                return False
            if self.modified_before_ts is not None and item.modified_timestamp > self.modified_before_ts:
                return False

        return True


def compile_search_filters(
    request: FileSearchRequest,
    *,
    now_local: datetime | None = None,
) -> CompiledSearchFilters:
    """Validate and compile FileSearchRequest filters."""
    ref_now = now_local or datetime.now().astimezone()
    clean_query = (
        validate_filename_query(request.query, request.match_mode)
        if request.query is not None and request.query.strip() != ""
        else None
    )

    allowed_exts: set[str] | None = None
    if request.extension is not None and request.extension.strip():
        norm_ext = normalize_extension(request.extension)
        allowed_exts = {norm_ext}
    if request.file_type is not None and request.file_type.strip():
        group_exts = resolve_file_type_extensions(request.file_type)
        if allowed_exts is None:
            allowed_exts = set(group_exts)
        else:
            allowed_exts &= set(group_exts)
            if not allowed_exts:
                raise FileControlError(
                    "INVALID_SEARCH_FILTER",
                    f"Extension '{request.extension}' conflicts with file_type '{request.file_type}'.",
                )

    entry_type = request.entry_type
    if (allowed_exts is not None or request.min_size_bytes is not None or request.max_size_bytes is not None) and entry_type == EntryTypeFilter.DIRECTORY:
        raise FileControlError(
            "INVALID_SEARCH_FILTER",
            "Extension, file_type, and file-size filters cannot be combined with entry_type='directory'.",
        )

    min_sz = request.min_size_bytes
    max_sz = request.max_size_bytes
    if min_sz is not None and min_sz < 0:
        raise FileControlError("INVALID_SEARCH_FILTER", "min_size_bytes cannot be negative.")
    if max_sz is not None and max_sz < 0:
        raise FileControlError("INVALID_SEARCH_FILTER", "max_size_bytes cannot be negative.")
    if min_sz is not None and max_sz is not None and min_sz > max_sz:
        raise FileControlError("INVALID_SEARCH_FILTER", "min_size_bytes cannot exceed max_size_bytes.")

    after_ts: float | None = None
    before_ts: float | None = None
    if request.modified_window:
        after_ts, before_ts = resolve_modified_window(request.modified_window, now_local=ref_now)
    if request.modified_after:
        explicit_after = _parse_iso_boundary(request.modified_after, is_upper_bound=False, now_local=ref_now)
        after_ts = max(after_ts, explicit_after) if after_ts is not None else explicit_after
    if request.modified_before:
        explicit_before = _parse_iso_boundary(request.modified_before, is_upper_bound=True, now_local=ref_now)
        before_ts = min(before_ts, explicit_before) if before_ts is not None else explicit_before

    if after_ts is not None and before_ts is not None and after_ts > before_ts:
        raise FileControlError("INVALID_SEARCH_FILTER", "modified_after cannot be later than modified_before.")

    return CompiledSearchFilters(
        query=clean_query,
        match_mode=request.match_mode,
        allowed_extensions=frozenset(allowed_exts) if allowed_exts is not None else None,
        entry_type=entry_type,
        min_size_bytes=min_sz,
        max_size_bytes=max_sz,
        modified_after_ts=after_ts,
        modified_before_ts=before_ts,
    )
