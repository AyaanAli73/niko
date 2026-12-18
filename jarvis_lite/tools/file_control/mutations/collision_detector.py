"""Conservative preflight collision detector using non-following stat and case-insensitive checks."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from jarvis_lite.tools.file_control.reparse_guard import inspect_path_reparse_state


@dataclass(frozen=True)
class CollisionCheckResult:
    collision_detected: bool
    error_code: str | None
    reason: str | None
    existing_entry_type: str | None = None
    existing_name: str | None = None


class CollisionDetector:
    """Detects direct, case-insensitive, broken-symlink, junction, and same-path destination collisions."""

    @staticmethod
    def check_destination(
        *,
        parent_dir: Path,
        destination_path: Path,
        requested_name: str,
        source_path: Path | None = None,
        allow_case_only_same_source: bool = False,
    ) -> CollisionCheckResult:
        # 1. Exact same lexical/case path when renaming
        if source_path is not None:
            if str(source_path) == str(destination_path) or source_path.name == requested_name:
                return CollisionCheckResult(
                    collision_detected=True,
                    error_code="DESTINATION_ALREADY_EXISTS",
                    reason=f"Source and destination names are identical ('{requested_name}').",
                )

        # 2. Direct non-following os.lstat check (catches broken symlinks and junctions!)
        if os.path.lexists(destination_path):
            if source_path is not None and source_path.name.casefold() == requested_name.casefold():
                # Case-only variant in same case-insensitive directory
                try:
                    src_st = os.lstat(source_path)
                    dst_st = os.lstat(destination_path)
                    same_inode = (
                        getattr(src_st, "st_ino", 0) != 0
                        and src_st.st_dev == dst_st.st_dev
                        and src_st.st_ino == dst_st.st_ino
                    )
                except OSError:
                    same_inode = False
                if same_inode and not allow_case_only_same_source:
                    return CollisionCheckResult(
                        collision_detected=True,
                        error_code="CASE_ONLY_RENAME_UNSUPPORTED",
                        reason=f"Case-only rename ('{source_path.name}' -> '{requested_name}') is disabled by policy.",
                        existing_entry_type="same_entry",
                        existing_name=destination_path.name,
                    )

            rep = inspect_path_reparse_state(destination_path)
            if rep.is_reparse_or_symlink:
                return CollisionCheckResult(
                    collision_detected=True,
                    error_code="DESTINATION_COLLISION",
                    reason=f"Destination '{requested_name}' is already occupied by a symbolic link or junction.",
                    existing_entry_type="reparse_point",
                    existing_name=destination_path.name,
                )
            etype = "directory" if os.path.isdir(destination_path) else "file"
            return CollisionCheckResult(
                collision_detected=True,
                error_code="DESTINATION_ALREADY_EXISTS",
                reason=f"Destination '{requested_name}' already exists ({etype}).",
                existing_entry_type=etype,
                existing_name=destination_path.name,
            )

        # 3. Bounded case-insensitive scan of immediate parent directory to catch case-only collisions
        req_cf = requested_name.casefold()
        src_cf = source_path.name.casefold() if source_path is not None else None
        try:
            with os.scandir(parent_dir) as it:
                for entry in it:
                    if entry.name.casefold() == req_cf:
                        if src_cf is not None and entry.name.casefold() == src_cf and not allow_case_only_same_source:
                            return CollisionCheckResult(
                                collision_detected=True,
                                error_code="CASE_ONLY_RENAME_UNSUPPORTED",
                                reason=f"Case-only rename ('{entry.name}' -> '{requested_name}') is disabled by policy.",
                                existing_name=entry.name,
                            )
                        return CollisionCheckResult(
                            collision_detected=True,
                            error_code="DESTINATION_COLLISION",
                            reason=f"Case-insensitive collision with existing entry '{entry.name}'.",
                            existing_name=entry.name,
                        )
        except OSError as exc:
            return CollisionCheckResult(
                collision_detected=True,
                error_code="FILE_SHARING_VIOLATION",
                reason=f"Cannot inspect destination directory namespace: {type(exc).__name__}",
            )

        return CollisionCheckResult(
            collision_detected=False,
            error_code=None,
            reason=None,
        )
