"""Scoped file discovery, path validation, known-folder resolution, and metadata inspection."""

from jarvis_lite.tools.file_control.errors import FILES_ERROR_CODES, FileControlError
from jarvis_lite.tools.file_control.known_folders import (
    discover_all_known_folders,
    discover_known_folder,
)
from jarvis_lite.tools.file_control.models import (
    ApprovedRoot,
    EntryTypeFilter,
    FileSearchMatch,
    FileSearchRequest,
    FileSearchSnapshot,
    FileSearchSummary,
    KnownFolderDiscovery,
    MatchMode,
    RootApprovalState,
    RootSource,
    SortOrder,
    TerminationReason,
)
from jarvis_lite.tools.file_control.path_validator import (
    is_remote_or_unc_path,
    is_within_root,
    safe_redact_path,
    validate_approved_subpath,
    validate_custom_root_candidate,
    validate_raw_path_syntax,
)
from jarvis_lite.tools.file_control.protected_paths import is_drive_root, is_protected_path
from jarvis_lite.tools.file_control.reparse_guard import (
    EntrySafetyReport,
    has_reparse_ancestor,
    inspect_path_reparse_state,
)
from jarvis_lite.tools.file_control.root_registry import ApprovedRootRegistry
from jarvis_lite.tools.file_control.search_service import FileSearchService

__all__ = [
    "ApprovedRoot",
    "ApprovedRootRegistry",
    "EntrySafetyReport",
    "EntryTypeFilter",
    "FILES_ERROR_CODES",
    "FileControlError",
    "FileSearchMatch",
    "FileSearchRequest",
    "FileSearchService",
    "FileSearchSnapshot",
    "FileSearchSummary",
    "KnownFolderDiscovery",
    "MatchMode",
    "RootApprovalState",
    "RootSource",
    "SortOrder",
    "TerminationReason",
    "discover_all_known_folders",
    "discover_known_folder",
    "has_reparse_ancestor",
    "inspect_path_reparse_state",
    "is_drive_root",
    "is_protected_path",
    "is_remote_or_unc_path",
    "is_within_root",
    "safe_redact_path",
    "validate_approved_subpath",
    "validate_custom_root_candidate",
    "validate_raw_path_syntax",
]
