"""High-level read-only FileSearchService orchestrating validation, bounded scanning, snapshots, and metadata inspection."""

from __future__ import annotations

import os
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from jarvis_lite.config.schema import FilesConfig
from jarvis_lite.tools.file_control.directory_scanner import scan_approved_roots
from jarvis_lite.tools.file_control.errors import FileControlError
from jarvis_lite.tools.file_control.models import (
    ApprovedRoot,
    EntryTypeFilter,
    FileSearchMatch,
    FileSearchRequest,
    FileSearchSummary,
    SortOrder,
    TerminationReason,
)
from jarvis_lite.tools.file_control.path_validator import (
    is_within_root,
    validate_approved_subpath,
    validate_raw_path_syntax,
)
from jarvis_lite.tools.file_control.result_snapshot import FileSearchSnapshotStore
from jarvis_lite.tools.file_control.result_sorting import sort_and_index_matches
from jarvis_lite.tools.file_control.root_registry import ApprovedRootRegistry
from jarvis_lite.tools.file_control.search_filters import compile_search_filters
from jarvis_lite.tools.file_control.verification import verify_live_target


class FileSearchService:
    """Scoped, read-only Windows file discovery and metadata inspection service."""

    def __init__(
        self,
        *,
        config: FilesConfig,
        project_root: Path | None = None,
        known_folder_resolver: Callable[[str], str | None] | None = None,
        home_dir: Path | None = None,
        session_id: str = "default",
    ) -> None:
        self._config = config
        self._project_root = project_root
        self._root_registry = ApprovedRootRegistry(
            config,
            project_root=project_root,
            known_folder_resolver=known_folder_resolver,
            home_dir=home_dir,
        )
        self._snapshot_store = FileSearchSnapshotStore(
            session_id=session_id,
            ttl_seconds=config.snapshot_ttl_seconds,
        )

    @property
    def config(self) -> FilesConfig:
        return self._config

    @property
    def root_registry(self) -> ApprovedRootRegistry:
        return self._root_registry

    @property
    def snapshot_store(self) -> FileSearchSnapshotStore:
        return self._snapshot_store

    def set_session_id(self, session_id: str) -> None:
        self._snapshot_store.set_session_id(session_id)

    def list_roots(self) -> list[ApprovedRoot]:
        return self._root_registry.list_roots()

    def _effective_limits(self, request: FileSearchRequest) -> tuple[int, int, float]:
        max_depth = self._config.default_max_depth if request.max_depth is None else int(request.max_depth)
        if max_depth < 0 or max_depth > self._config.hard_max_depth:
            raise FileControlError(
                "SEARCH_DEPTH_LIMIT_EXCEEDED",
                f"max_depth={max_depth} is outside allowed range [0, {self._config.hard_max_depth}].",
            )
        limit = self._config.default_result_limit if request.limit is None else int(request.limit)
        if limit < 1 or limit > self._config.max_result_limit:
            raise FileControlError(
                "INVALID_SEARCH_FILTER",
                f"limit={limit} must be between 1 and {self._config.max_result_limit}.",
            )
        timeout = self._config.default_timeout_seconds if request.timeout_seconds is None else float(request.timeout_seconds)
        if timeout <= 0 or timeout > float(self._config.max_timeout_seconds):
            raise FileControlError(
                "INVALID_SEARCH_FILTER",
                f"timeout_seconds={timeout} must be > 0 and <= {self._config.max_timeout_seconds}.",
            )
        return max_depth, limit, timeout

    def find(
        self,
        request: FileSearchRequest,
        *,
        cancel_token: Any = None,
    ) -> FileSearchSummary:
        """Execute a bounded read-only file search strictly inside approved roots."""
        approved = self._root_registry.resolve_requested_roots(request.root)
        max_depth, limit, timeout_sec = self._effective_limits(request)
        filters = compile_search_filters(request)

        targets: list[tuple[ApprovedRoot, Path]] = []
        if request.subpath:
            if len(approved) != 1 or approved[0].resolved_path is None:
                raise FileControlError(
                    "INVALID_SEARCH_FILTER",
                    "Specify a single approved root when filtering by 'subpath'.",
                )
            start_dir = validate_approved_subpath(
                approved[0].resolved_path,
                request.subpath,
                project_root=self._project_root,
                allow_reparse_points=self._config.allow_reparse_point_traversal,
            )
            if not os.path.isdir(start_dir):
                raise FileControlError(
                    "FILE_NOT_FOUND",
                    f"Subpath '{request.subpath}' is not an existing directory inside '{approved[0].root_id}'.",
                )
            targets.append((approved[0], start_dir))
        else:
            for root_entry in approved:
                if root_entry.resolved_path is not None:
                    targets.append((root_entry, root_entry.resolved_path))

        root_ids = tuple(r.root_id for r, _ in targets)
        sort_by = SortOrder.MODIFIED_DESC if request.latest else request.sort_by

        if request.dry_run:
            return FileSearchSummary(
                status="DRY_RUN",
                termination_reason=TerminationReason.COMPLETED,
                roots_searched=root_ids,
                matches=(),
                total_candidates_matched=0,
                returned_count=0,
                complete=True,
                partial=False,
                message=(
                    f"Dry run validated for root(s) {', '.join(root_ids)} "
                    f"(max_depth={max_depth}, limit={limit}, timeout={timeout_sec}s); no disk scan performed."
                ),
            )

        scan = scan_approved_roots(
            targets=targets,
            filters=filters,
            config=self._config,
            max_depth=max_depth,
            timeout_seconds=timeout_sec,
            project_root=self._project_root,
            cancel_token=cancel_token,
        )

        sorted_matches = sort_and_index_matches(
            scan.candidates,
            sort_by=sort_by,
            query=filters.query,
            limit=limit,
        )

        # Distinguish truncated by result limit vs incomplete scan
        if scan.termination_reason == TerminationReason.COMPLETED and scan.total_candidates_matched > len(sorted_matches):
            term_reason = TerminationReason.LIMIT_REACHED
            is_complete = False
        else:
            term_reason = scan.termination_reason
            is_complete = scan.complete

        snapshot_id: str | None = None
        if sorted_matches:
            snap = self._snapshot_store.store(
                roots_searched=root_ids,
                query_summary=self._describe_request(request),
                matches=sorted_matches,
            )
            snapshot_id = snap.snapshot_id

        if scan.termination_reason == TerminationReason.CANCELLED:
            status = "CANCELLED"
            err_code: str | None = "SEARCH_CANCELLED"
            msg = "File search was cancelled cleanly."
        elif scan.termination_reason == TerminationReason.TIMEOUT:
            status = "TIMEOUT" if not sorted_matches else "PARTIAL"
            err_code = "SEARCH_TIMEOUT"
            msg = f"Search reached timeout ({timeout_sec}s); returning {len(sorted_matches)} verified match(es) observed before deadline."
        elif not is_complete and scan.termination_reason in {
            TerminationReason.SCAN_LIMIT_REACHED,
            TerminationReason.DEPTH_LIMIT_REACHED,
        }:
            status = "PARTIAL" if sorted_matches else "EMPTY"
            err_code = None
            msg = (
                f"Bounded scan stopped at {scan.termination_reason.value}; "
                f"returned {len(sorted_matches)} of {scan.total_candidates_matched} candidate match(es)."
            )
        elif not sorted_matches:
            status = "EMPTY"
            err_code = None
            msg = f"No matching items found inside {', '.join(root_ids)}."
        elif not is_complete:
            status = "PARTIAL"
            err_code = None
            msg = f"Showing top {len(sorted_matches)} of {scan.total_candidates_matched} match(es) in {', '.join(root_ids)}."
        else:
            status = "VERIFIED"
            err_code = None
            msg = f"Found {len(sorted_matches)} match(es) in {', '.join(root_ids)}."

        return FileSearchSummary(
            status=status,
            termination_reason=term_reason,
            roots_searched=root_ids,
            matches=sorted_matches,
            total_candidates_matched=scan.total_candidates_matched,
            returned_count=len(sorted_matches),
            scanned_entries=scan.scanned_entries,
            scanned_directories=scan.scanned_directories,
            max_depth_reached=scan.max_depth_reached,
            skipped_reparse_points=scan.skipped_reparse_points,
            skipped_protected_dirs=scan.skipped_protected_dirs,
            skipped_cloud_placeholders=scan.skipped_cloud_placeholders,
            skipped_inaccessible=scan.skipped_inaccessible,
            complete=is_complete,
            partial=not is_complete and len(sorted_matches) > 0,
            elapsed_ms=scan.elapsed_ms,
            snapshot_id=snapshot_id,
            error_code=err_code,
            message=msg,
        )

    def list_directory(
        self,
        *,
        root: str,
        subpath: str | None = None,
        entry_type: EntryTypeFilter = EntryTypeFilter.ANY,
        sort_by: SortOrder = SortOrder.NAME_ASC,
        limit: int | None = None,
        timeout_seconds: float | None = None,
        dry_run: bool = False,
        cancel_token: Any = None,
    ) -> FileSearchSummary:
        """List immediate children (max_depth=0) of an approved root or subpath."""
        req = FileSearchRequest(
            root=root,
            subpath=subpath,
            entry_type=entry_type,
            sort_by=sort_by,
            max_depth=0,
            limit=limit,
            timeout_seconds=timeout_seconds,
            dry_run=dry_run,
        )
        return self.find(req, cancel_token=cancel_token)

    def find_latest(
        self,
        *,
        root: str | None = None,
        extension: str | None = None,
        file_type: str | None = None,
        limit: int = 5,
        max_depth: int | None = None,
        timeout_seconds: float | None = None,
        dry_run: bool = False,
        cancel_token: Any = None,
    ) -> FileSearchSummary:
        """Return newest files inside approved root(s) ordered by modified timestamp descending."""
        req = FileSearchRequest(
            root=root,
            extension=extension,
            file_type=file_type,
            entry_type=EntryTypeFilter.FILE,
            latest=True,
            sort_by=SortOrder.MODIFIED_DESC,
            max_depth=max_depth,
            limit=limit,
            timeout_seconds=timeout_seconds,
            dry_run=dry_run,
        )
        return self.find(req, cancel_token=cancel_token)

    def get_metadata(
        self,
        *,
        index: int | None = None,
        path: str | None = None,
        snapshot_id: str | None = None,
        root: str | None = None,
        dry_run: bool = False,
    ) -> FileSearchMatch | dict[str, Any]:
        """Inspect verified metadata by 1-based snapshot index or approved path (never reads file contents)."""
        started = time.monotonic()
        if not self._config.enabled:
            raise FileControlError(
                "FILES_FEATURE_DISABLED",
                "Scoped file search is disabled in configuration.",
            )
        all_roots = self._root_registry.list_roots()
        searchable_roots = [r for r in all_roots if r.is_searchable]
        if not searchable_roots:
            # Ensure proper distinction between unapproved vs unavailable
            self._root_registry.resolve_requested_roots(root)

        if index is not None:
            _, cached_match = self._snapshot_store.resolve_index(index, snapshot_id=snapshot_id)
            if dry_run:
                return {
                    "dry_run": True,
                    "index": index,
                    "target": cached_match.relative_path,
                    "root_id": cached_match.root_id,
                    "elapsed_ms": round((time.monotonic() - started) * 1000.0, 2),
                }
            return verify_live_target(
                target_path=Path(cached_match.full_path),
                approved_roots=searchable_roots,
                config=self._config,
                project_root=self._project_root,
                snapshot_match=cached_match,
            )

        if path is not None:
            cleaned = validate_raw_path_syntax(path, allow_relative=True)
            cand = Path(cleaned)
            resolved_target: Path | None = None
            if cand.is_absolute():
                resolved_target = Path(os.path.abspath(str(cand)))
            elif root:
                chosen = self._root_registry.resolve_requested_roots(root)[0]
                if chosen.resolved_path is not None:
                    resolved_target = validate_approved_subpath(
                        chosen.resolved_path,
                        cleaned,
                        project_root=self._project_root,
                        allow_reparse_points=self._config.allow_reparse_point_traversal,
                    )
            else:
                for sr in searchable_roots:
                    if sr.resolved_path is not None:
                        attempt = Path(os.path.abspath(str(sr.resolved_path / cleaned)))
                        if is_within_root(attempt, sr.resolved_path) and os.path.lexists(attempt):
                            resolved_target = attempt
                            break
                if resolved_target is None and len(searchable_roots) == 1 and searchable_roots[0].resolved_path:
                    resolved_target = validate_approved_subpath(
                        searchable_roots[0].resolved_path,
                        cleaned,
                        project_root=self._project_root,
                        allow_reparse_points=self._config.allow_reparse_point_traversal,
                    )
            if resolved_target is None:
                raise FileControlError(
                    "PATH_OUTSIDE_APPROVED_ROOTS",
                    "Target path could not be matched inside any currently approved root.",
                )
            if dry_run:
                return {
                    "dry_run": True,
                    "target_name": resolved_target.name,
                    "elapsed_ms": round((time.monotonic() - started) * 1000.0, 2),
                }
            return verify_live_target(
                target_path=resolved_target,
                approved_roots=searchable_roots,
                config=self._config,
                project_root=self._project_root,
                snapshot_match=None,
            )

        raise FileControlError(
            "INVALID_SEARCH_FILTER",
            "Specify either 'index' (from recent search results) or an approved 'path' to inspect metadata.",
        )

    def get_search_status(self) -> dict[str, Any]:
        all_roots = self.list_roots()
        return {
            "enabled": self._config.enabled,
            "approved_root_count": sum(1 for r in all_roots if r.is_searchable),
            "approved_roots": [r.root_id for r in all_roots if r.is_searchable],
            "snapshot": self._snapshot_store.get_status(),
        }

    def clear_search_context(self) -> int:
        return self._snapshot_store.clear()

    @staticmethod
    def _describe_request(req: FileSearchRequest) -> str:
        parts: list[str] = []
        if req.root:
            parts.append(f"root={req.root}")
        if req.query:
            parts.append(f"query={req.query}")
        if req.extension:
            parts.append(f"ext={req.extension}")
        if req.file_type:
            parts.append(f"type={req.file_type}")
        if req.modified_window:
            parts.append(f"window={req.modified_window}")
        if req.latest:
            parts.append("latest=true")
        return ", ".join(parts) or "all"
