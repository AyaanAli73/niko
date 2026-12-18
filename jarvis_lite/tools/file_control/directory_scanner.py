"""Bounded, read-only, race-aware iterative os.scandir filesystem scanner."""

from __future__ import annotations

import os
import stat
import threading
import time
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from jarvis_lite.config.schema import FilesConfig
from jarvis_lite.tools.file_control.metadata import extract_entry_metadata
from jarvis_lite.tools.file_control.models import (
    ApprovedRoot,
    FileSearchMatch,
    TerminationReason,
)
from jarvis_lite.tools.file_control.path_validator import is_within_root
from jarvis_lite.tools.file_control.protected_paths import is_protected_path
from jarvis_lite.tools.file_control.reparse_guard import inspect_scandir_entry
from jarvis_lite.tools.file_control.search_filters import CompiledSearchFilters

MAX_BUFFERED_CANDIDATES = 2000


@dataclass
class ScanOutcome:
    """Raw bounded scan outcome prior to global sorting and snapshot storage."""

    candidates: list[FileSearchMatch]
    total_candidates_matched: int
    termination_reason: TerminationReason
    scanned_entries: int
    scanned_directories: int
    max_depth_reached: int
    skipped_reparse_points: int
    skipped_protected_dirs: int
    skipped_cloud_placeholders: int
    skipped_inaccessible: int
    complete: bool
    elapsed_ms: float


def _is_cancelled(cancel_token: Any) -> bool:
    if cancel_token is None:
        return False
    if isinstance(cancel_token, threading.Event):
        return cancel_token.is_set()
    is_cancelled_attr = getattr(cancel_token, "is_cancelled", None)
    if callable(is_cancelled_attr):
        return bool(is_cancelled_attr())
    if isinstance(is_cancelled_attr, bool):
        return is_cancelled_attr
    cancelled_attr = getattr(cancel_token, "cancelled", None)
    if callable(cancelled_attr):
        return bool(cancelled_attr())
    if isinstance(cancelled_attr, bool):
        return cancelled_attr
    return False


def scan_approved_roots(
    *,
    targets: list[tuple[ApprovedRoot, Path]],
    filters: CompiledSearchFilters,
    config: FilesConfig,
    max_depth: int,
    timeout_seconds: float,
    project_root: Path | None = None,
    cancel_token: Any = None,
) -> ScanOutcome:
    """Iteratively traverse approved start directories with os.scandir under strict safety & resource bounds."""
    started = time.monotonic()
    deadline = started + timeout_seconds

    candidates: list[FileSearchMatch] = []
    total_matched = 0
    scanned_entries = 0
    scanned_directories = 0
    max_depth_reached = 0
    skipped_reparse = 0
    skipped_protected = 0
    skipped_cloud = 0
    skipped_inaccessible = 0
    depth_limited = False
    termination = TerminationReason.COMPLETED

    # Queue holds (root_entry, root_abs_path, current_dir_path, depth)
    queue: deque[tuple[ApprovedRoot, Path, Path, int]] = deque()
    for root_entry, start_dir in targets:
        if root_entry.resolved_path is None:
            continue
        root_abs = Path(os.path.abspath(str(root_entry.resolved_path)))
        queue.append((root_entry, root_abs, Path(os.path.abspath(str(start_dir))), 0))

    while queue:
        if _is_cancelled(cancel_token):
            termination = TerminationReason.CANCELLED
            break
        if time.monotonic() >= deadline:
            termination = TerminationReason.TIMEOUT
            break
        if scanned_directories >= config.max_scanned_directories or scanned_entries >= config.max_scanned_entries:
            termination = TerminationReason.SCAN_LIMIT_REACHED
            break

        root_entry, root_abs, cur_dir, depth = queue.popleft()

        # Revalidate containment and protected status right before opening directory
        if not is_within_root(cur_dir, root_abs):
            skipped_protected += 1
            continue
        prot, _ = is_protected_path(cur_dir, project_root=project_root, root_path=root_abs)
        if prot:
            skipped_protected += 1
            continue

        scanned_directories += 1
        if depth > max_depth_reached:
            max_depth_reached = depth

        try:
            dir_iter = os.scandir(cur_dir)
        except (OSError, PermissionError):
            skipped_inaccessible += 1
            continue

        subdirs_here: list[Path] = []
        aborted = False

        with dir_iter:
            try:
                entries = sorted(dir_iter, key=lambda e: e.name.casefold())
            except (OSError, PermissionError):
                skipped_inaccessible += 1
                continue

            for entry in entries:
                if _is_cancelled(cancel_token):
                    termination = TerminationReason.CANCELLED
                    aborted = True
                    break
                if time.monotonic() >= deadline:
                    termination = TerminationReason.TIMEOUT
                    aborted = True
                    break
                if scanned_entries >= config.max_scanned_entries:
                    termination = TerminationReason.SCAN_LIMIT_REACHED
                    aborted = True
                    break

                scanned_entries += 1
                entry_path = Path(entry.path)
                if not is_within_root(entry_path, root_abs):
                    skipped_protected += 1
                    continue

                safety, st = inspect_scandir_entry(entry)
                if not safety.exists or st is None:
                    skipped_inaccessible += 1
                    continue

                if safety.is_reparse_or_symlink and not config.allow_reparse_point_traversal:
                    skipped_reparse += 1
                    continue

                if safety.is_cloud_placeholder and not config.allow_cloud_placeholder_hydration:
                    skipped_cloud += 1
                    continue

                is_dir = stat.S_ISDIR(st.st_mode)
                prot_entry, _ = is_protected_path(entry_path, project_root=project_root, root_path=root_abs)
                if prot_entry and not config.allow_protected_directories:
                    skipped_protected += 1
                    continue

                if is_dir:
                    if depth + 1 <= max_depth:
                        subdirs_here.append(entry_path)
                    else:
                        depth_limited = True

                if filters.matches_entry(entry.name, is_dir):
                    meta = extract_entry_metadata(
                        path=entry_path,
                        root_id=root_entry.root_id,
                        root_path=root_abs,
                        st=st,
                        safety=safety,
                        depth=depth,
                        index=0,
                    )
                    if filters.matches_metadata(meta):
                        total_matched += 1
                        if len(candidates) < MAX_BUFFERED_CANDIDATES:
                            candidates.append(meta)

        if aborted:
            break

        for sd in subdirs_here:
            queue.append((root_entry, root_abs, sd, depth + 1))

    if termination == TerminationReason.COMPLETED and depth_limited and max_depth > 0:
        termination = TerminationReason.DEPTH_LIMIT_REACHED

    elapsed_ms = round((time.monotonic() - started) * 1000.0, 2)
    complete = termination == TerminationReason.COMPLETED
    return ScanOutcome(
        candidates=candidates,
        total_candidates_matched=total_matched,
        termination_reason=termination,
        scanned_entries=scanned_entries,
        scanned_directories=scanned_directories,
        max_depth_reached=max_depth_reached,
        skipped_reparse_points=skipped_reparse,
        skipped_protected_dirs=skipped_protected,
        skipped_cloud_placeholders=skipped_cloud,
        skipped_inaccessible=skipped_inaccessible,
        complete=complete,
        elapsed_ms=elapsed_ms,
    )
