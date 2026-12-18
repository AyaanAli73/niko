"""Live verification for file/directory targets and snapshot freshness."""

from __future__ import annotations

import os
from pathlib import Path

from jarvis_lite.config.schema import FilesConfig
from jarvis_lite.tools.file_control.errors import FileControlError
from jarvis_lite.tools.file_control.metadata import extract_entry_metadata
from jarvis_lite.tools.file_control.models import ApprovedRoot, FileSearchMatch
from jarvis_lite.tools.file_control.path_validator import is_within_root
from jarvis_lite.tools.file_control.protected_paths import is_protected_path
from jarvis_lite.tools.file_control.reparse_guard import (
    has_reparse_ancestor,
    inspect_path_reparse_state,
)


def verify_live_target(
    *,
    target_path: Path,
    approved_roots: list[ApprovedRoot],
    config: FilesConfig,
    project_root: Path | None = None,
    snapshot_match: FileSearchMatch | None = None,
) -> FileSearchMatch:
    """Re-verify containment, reparse/protected guards, and live lstat before inspecting metadata."""
    abs_target = Path(os.path.abspath(str(target_path)))

    matched_root: ApprovedRoot | None = None
    for root in approved_roots:
        if root.is_searchable and root.resolved_path is not None:
            root_abs = Path(os.path.abspath(str(root.resolved_path)))
            if is_within_root(abs_target, root_abs):
                matched_root = root
                break

    if matched_root is None or matched_root.resolved_path is None:
        raise FileControlError(
            "PATH_OUTSIDE_APPROVED_ROOTS",
            "Target path is outside all currently approved search roots.",
        )

    prot, reason = is_protected_path(abs_target, project_root=project_root, root_path=matched_root.resolved_path)
    if prot and not config.allow_protected_directories:
        raise FileControlError(
            "PROTECTED_PATH_BLOCKED",
            reason or "Target path is protected.",
        )

    if not config.allow_reparse_point_traversal:
        has_rep, _ = has_reparse_ancestor(abs_target, stop_at=matched_root.resolved_path)
        if has_rep:
            raise FileControlError(
                "REPARSE_POINT_SKIPPED",
                "Target path or an ancestor directory is a symbolic link or directory junction.",
            )

    try:
        st = os.lstat(abs_target)
    except OSError as exc:
        if snapshot_match is not None:
            raise FileControlError(
                "FILE_REFERENCE_STALE",
                f"Cached match '{snapshot_match.name}' no longer exists or is inaccessible.",
            ) from exc
        raise FileControlError(
            "FILE_NOT_FOUND",
            f"Target path '{abs_target.name}' does not exist or cannot be inspected.",
        ) from exc

    safety = inspect_path_reparse_state(abs_target, stat_result=st)
    if safety.is_reparse_or_symlink and not config.allow_reparse_point_traversal:
        raise FileControlError("REPARSE_POINT_SKIPPED", "Target is a symbolic link or reparse point.")
    if safety.is_cloud_placeholder and not config.allow_cloud_placeholder_hydration:
        raise FileControlError("CLOUD_PLACEHOLDER_SKIPPED", "Target is an offline cloud placeholder.")

    live_match = extract_entry_metadata(
        path=abs_target,
        root_id=matched_root.root_id,
        root_path=matched_root.resolved_path,
        st=st,
        safety=safety,
        depth=snapshot_match.depth if snapshot_match else 0,
        index=snapshot_match.index if snapshot_match else 1,
    )

    if snapshot_match is not None:
        if (
            live_match.entry_type != snapshot_match.entry_type
            or live_match.size_bytes != snapshot_match.size_bytes
            or (
                snapshot_match.modified_timestamp is not None
                and live_match.modified_timestamp is not None
                and abs(live_match.modified_timestamp - snapshot_match.modified_timestamp) > 0.001
            )
        ):
            raise FileControlError(
                "FILE_REFERENCE_STALE",
                f"Target '{snapshot_match.name}' changed on disk after search snapshot was captured.",
                details={"live_modified_at_utc": live_match.modified_at_utc},
            )

    return live_match
