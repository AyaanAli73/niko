"""Temporary, session-bound file search result snapshot store with TTL expiry."""

from __future__ import annotations

import os
import threading
import time
import uuid
from datetime import datetime, timezone

from jarvis_lite.tools.file_control.errors import FileControlError
from jarvis_lite.tools.file_control.models import FileSearchMatch, FileSearchSnapshot

MAX_KEPT_SNAPSHOTS = 5


class FileSearchSnapshotStore:
    """In-memory bounded snapshot history (clears on session reset or TTL expiration)."""

    def __init__(self, *, session_id: str = "default", ttl_seconds: int = 300) -> None:
        self._session_id = session_id
        self._ttl_seconds = max(30, int(ttl_seconds))
        self._lock = threading.Lock()
        self._snapshots: list[FileSearchSnapshot] = []

    @property
    def session_id(self) -> str:
        return self._session_id

    def set_session_id(self, session_id: str) -> None:
        with self._lock:
            if session_id and session_id != self._session_id:
                self._snapshots.clear()
                self._session_id = session_id

    def store(
        self,
        *,
        roots_searched: tuple[str, ...],
        query_summary: str,
        matches: tuple[FileSearchMatch, ...],
    ) -> FileSearchSnapshot:
        now_m = time.monotonic()
        snap = FileSearchSnapshot(
            snapshot_id=uuid.uuid4().hex[:12],
            session_id=self._session_id,
            created_at_utc=datetime.now(timezone.utc).isoformat(timespec="seconds"),
            created_monotonic=now_m,
            expires_monotonic=now_m + float(self._ttl_seconds),
            roots_searched=roots_searched,
            query_summary=query_summary,
            matches=matches,
        )
        with self._lock:
            self._snapshots.append(snap)
            if len(self._snapshots) > MAX_KEPT_SNAPSHOTS:
                self._snapshots = self._snapshots[-MAX_KEPT_SNAPSHOTS:]
        return snap

    def resolve_index(
        self,
        index: int,
        *,
        snapshot_id: str | None = None,
    ) -> tuple[FileSearchSnapshot, FileSearchMatch]:
        if index < 1:
            raise FileControlError(
                "INVALID_SEARCH_FILTER",
                "Result index must be 1 or greater (1-based numbering).",
            )
        with self._lock:
            self._prune_expired_locked()
            if not self._snapshots:
                raise FileControlError(
                    "SEARCH_SNAPSHOT_EXPIRED",
                    "No active file search snapshot exists in this session (it may have expired or been cleared).",
                    remediation="Run a scoped file search first (e.g. 'Find PDF files in Downloads').",
                )
            target_snap: FileSearchSnapshot | None = None
            if snapshot_id:
                for s in reversed(self._snapshots):
                    if s.snapshot_id == snapshot_id:
                        target_snap = s
                        break
                if target_snap is None:
                    raise FileControlError(
                        "SEARCH_SNAPSHOT_EXPIRED",
                        f"Search snapshot '{snapshot_id}' is no longer available or has expired.",
                    )
            else:
                target_snap = self._snapshots[-1]

            match = target_snap.get_by_index(index)
            if match is None:
                raise FileControlError(
                    "FILE_NOT_FOUND",
                    f"Result index {index} is out of range (last search returned {len(target_snap.matches)} match(es)).",
                )
            return target_snap, match

    def get_status(self) -> dict[str, object]:
        with self._lock:
            self._prune_expired_locked()
            latest = self._snapshots[-1] if self._snapshots else None
            return {
                "session_id": self._session_id,
                "active_snapshots": len(self._snapshots),
                "ttl_seconds": self._ttl_seconds,
                "latest_snapshot_id": latest.snapshot_id if latest else None,
                "latest_created_at_utc": latest.created_at_utc if latest else None,
                "latest_match_count": len(latest.matches) if latest else 0,
                "latest_roots": list(latest.roots_searched) if latest else [],
                "latest_query_summary": latest.query_summary if latest else "",
            }

    def clear(self) -> int:
        with self._lock:
            count = len(self._snapshots)
            self._snapshots.clear()
            return count

    def invalidate_after_mutation(
        self,
        *,
        root_id: str,
        affected_relative_paths: tuple[str, ...],
        is_directory_rename: bool = False,
    ) -> int:
        """Invalidate snapshots referencing mutated/renamed files, destinations, or renamed folder subtrees."""
        norm_targets = {
            os.path.normcase(p.strip("\\/"))
            for p in affected_relative_paths
            if p and p.strip("\\/")
        }
        if not norm_targets:
            return 0
        with self._lock:
            kept: list[FileSearchSnapshot] = []
            removed = 0
            for snap in self._snapshots:
                if root_id not in snap.roots_searched:
                    kept.append(snap)
                    continue
                stale = False
                for match in snap.matches:
                    if match.root_id != root_id:
                        continue
                    rel_cf = os.path.normcase(match.relative_path.strip("\\/"))
                    if rel_cf in norm_targets:
                        stale = True
                        break
                    if is_directory_rename:
                        for tgt in norm_targets:
                            if rel_cf.startswith(tgt + "\\") or rel_cf.startswith(tgt + "/"):
                                stale = True
                                break
                    if stale:
                        break
                if stale:
                    removed += 1
                else:
                    kept.append(snap)
            self._snapshots = kept
            return removed

    def _prune_expired_locked(self) -> None:
        now_m = time.monotonic()
        self._snapshots = [s for s in self._snapshots if s.expires_monotonic > now_m]
