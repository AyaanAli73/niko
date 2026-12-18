"""Typed data models for scoped file discovery, filtering, snapshots, and results."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any


class RootSource(str, Enum):
    WINDOWS_KNOWN_FOLDER = "WINDOWS_KNOWN_FOLDER"
    UNVERIFIED_FALLBACK = "UNVERIFIED_FALLBACK"
    USER_CONFIGURED_CUSTOM = "USER_CONFIGURED_CUSTOM"


class RootApprovalState(str, Enum):
    APPROVED = "APPROVED"
    UNAPPROVED = "UNAPPROVED"
    MISSING_ON_DISK = "MISSING_ON_DISK"
    INVALID_OR_UNSAFE = "INVALID_OR_UNSAFE"
    DISABLED = "DISABLED"


class TerminationReason(str, Enum):
    COMPLETED = "COMPLETED"
    LIMIT_REACHED = "LIMIT_REACHED"
    SCAN_LIMIT_REACHED = "SCAN_LIMIT_REACHED"
    DEPTH_LIMIT_REACHED = "DEPTH_LIMIT_REACHED"
    TIMEOUT = "TIMEOUT"
    CANCELLED = "CANCELLED"
    UNAVAILABLE = "UNAVAILABLE"


class MatchMode(str, Enum):
    EXACT = "exact"
    CONTAINS = "contains"
    PREFIX = "prefix"
    SUFFIX = "suffix"
    GLOB = "glob"


class SortOrder(str, Enum):
    RELEVANCE = "relevance"
    MODIFIED_DESC = "modified_desc"
    MODIFIED_ASC = "modified_asc"
    NAME_ASC = "name_asc"
    NAME_DESC = "name_desc"
    SIZE_DESC = "size_desc"
    SIZE_ASC = "size_asc"


class EntryTypeFilter(str, Enum):
    FILE = "file"
    DIRECTORY = "directory"
    ANY = "any"


@dataclass(frozen=True)
class KnownFolderDiscovery:
    """Result of Windows Known Folder resolution (strictly separate from approval)."""

    root_id: str
    display_name: str
    raw_path: str | None
    resolved_path: Path | None
    source: RootSource
    exists: bool
    is_directory: bool
    is_reparse_point: bool
    error: str | None = None

    def to_dict(self, *, include_personal_paths: bool = False) -> dict[str, Any]:
        return {
            "root_id": self.root_id,
            "display_name": self.display_name,
            "resolved_path": str(self.resolved_path) if (include_personal_paths and self.resolved_path) else f"<known_folder:{self.root_id}>",
            "source": self.source.value,
            "exists": self.exists,
            "is_directory": self.is_directory,
            "is_reparse_point": self.is_reparse_point,
            "error": self.error,
        }


@dataclass(frozen=True)
class ApprovedRoot:
    """Validated root entry combining configuration approval and live disk verification."""

    root_id: str
    display_name: str
    aliases: tuple[str, ...]
    raw_path: str
    resolved_path: Path | None
    source: RootSource
    approval_state: RootApprovalState
    configured_approved: bool
    exists: bool
    is_directory: bool
    is_reparse_point: bool
    is_remote_or_unc: bool
    reason: str = ""

    @property
    def is_searchable(self) -> bool:
        return (
            self.approval_state == RootApprovalState.APPROVED
            and self.configured_approved
            and self.resolved_path is not None
            and self.exists
            and self.is_directory
            and not self.is_reparse_point
            and not self.is_remote_or_unc
        )

    def to_dict(self, *, include_personal_paths: bool = True) -> dict[str, Any]:
        display_path = (
            str(self.resolved_path)
            if (include_personal_paths and self.resolved_path is not None)
            else f"<root:{self.root_id}>"
        )
        return {
            "root_id": self.root_id,
            "display_name": self.display_name,
            "aliases": list(self.aliases),
            "resolved_path": display_path,
            "source": self.source.value,
            "approval_state": self.approval_state.value,
            "configured_approved": self.configured_approved,
            "searchable": self.is_searchable,
            "exists": self.exists,
            "is_directory": self.is_directory,
            "is_reparse_point": self.is_reparse_point,
            "is_remote_or_unc": self.is_remote_or_unc,
            "reason": self.reason,
        }


@dataclass(frozen=True)
class FileSearchRequest:
    """Validated request parameters for bounded scoped file search."""

    root: str | None = None
    subpath: str | None = None
    query: str | None = None
    match_mode: MatchMode = MatchMode.CONTAINS
    extension: str | None = None
    file_type: str | None = None
    entry_type: EntryTypeFilter = EntryTypeFilter.ANY
    min_size_bytes: int | None = None
    max_size_bytes: int | None = None
    modified_after: str | None = None
    modified_before: str | None = None
    modified_window: str | None = None
    latest: bool = False
    sort_by: SortOrder = SortOrder.RELEVANCE
    max_depth: int | None = None
    limit: int | None = None
    timeout_seconds: float | None = None
    dry_run: bool = False


@dataclass(frozen=True)
class FileSearchMatch:
    """Observed metadata record for a matching file or directory (no file contents read)."""

    index: int
    name: str
    extension: str
    root_id: str
    relative_path: str
    full_path: str
    entry_type: str  # "file" or "directory"
    size_bytes: int | None
    created_at_utc: str | None
    modified_at_utc: str | None
    created_timestamp: float | None
    modified_timestamp: float | None
    depth: int
    read_only: bool
    hidden: bool
    created_time_note: str | None = None

    def to_dict(self, *, include_full_path: bool = True) -> dict[str, Any]:
        data = asdict(self)
        if not include_full_path:
            data["full_path"] = f"{self.root_id}:{self.relative_path}"
        return data


@dataclass(frozen=True)
class FileSearchSummary:
    """Canonical result summary returned by FileSearchService."""

    status: str  # VERIFIED, PARTIAL, EMPTY, FAILED, CANCELLED, TIMEOUT, DRY_RUN
    termination_reason: TerminationReason
    roots_searched: tuple[str, ...]
    matches: tuple[FileSearchMatch, ...] = ()
    total_candidates_matched: int = 0
    returned_count: int = 0
    scanned_entries: int = 0
    scanned_directories: int = 0
    max_depth_reached: int = 0
    skipped_reparse_points: int = 0
    skipped_protected_dirs: int = 0
    skipped_cloud_placeholders: int = 0
    skipped_inaccessible: int = 0
    complete: bool = True
    partial: bool = False
    elapsed_ms: float = 0.0
    snapshot_id: str | None = None
    error_code: str | None = None
    message: str = ""

    def to_dict(self, *, include_full_paths: bool = True) -> dict[str, Any]:
        return {
            "status": self.status,
            "termination_reason": self.termination_reason.value,
            "roots_searched": list(self.roots_searched),
            "matches": [m.to_dict(include_full_path=include_full_paths) for m in self.matches],
            "total_candidates_matched": self.total_candidates_matched,
            "returned_count": self.returned_count,
            "scanned_entries": self.scanned_entries,
            "scanned_directories": self.scanned_directories,
            "max_depth_reached": self.max_depth_reached,
            "skipped_reparse_points": self.skipped_reparse_points,
            "skipped_protected_dirs": self.skipped_protected_dirs,
            "skipped_cloud_placeholders": self.skipped_cloud_placeholders,
            "skipped_inaccessible": self.skipped_inaccessible,
            "complete": self.complete,
            "partial": self.partial,
            "elapsed_ms": self.elapsed_ms,
            "snapshot_id": self.snapshot_id,
            "error_code": self.error_code,
            "message": self.message,
        }


@dataclass(frozen=True)
class FileSearchSnapshot:
    """Temporary in-memory search snapshot mapping 1-based result indices to paths."""

    snapshot_id: str
    session_id: str
    created_at_utc: str
    created_monotonic: float
    expires_monotonic: float
    roots_searched: tuple[str, ...]
    query_summary: str
    matches: tuple[FileSearchMatch, ...] = field(default_factory=tuple)

    def get_by_index(self, index: int) -> FileSearchMatch | None:
        if index < 1 or index > len(self.matches):
            return None
        return self.matches[index - 1]
