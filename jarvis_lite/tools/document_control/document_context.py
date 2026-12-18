"""Session-local DocumentContext tracking with identity & root invalidation."""

from __future__ import annotations

import os
import threading
import time
from datetime import datetime, timezone

from jarvis_lite.tools.document_control.models import DocumentContext, DocumentTarget
from jarvis_lite.tools.file_control.mutations.destination_resolver import inspect_object_identity
from jarvis_lite.tools.file_control.mutations.errors import FileMutationError


class DocumentContextStore:
    """Bounded, session-bound current-document state without persistent reading history."""

    def __init__(self, *, session_id: str = "default", ttl_seconds: int = 300) -> None:
        self._session_id = session_id
        self._ttl_seconds = max(30, int(ttl_seconds))
        self._lock = threading.Lock()
        self._current: DocumentContext | None = None

    @property
    def session_id(self) -> str:
        return self._session_id

    def set_session_id(self, session_id: str) -> None:
        with self._lock:
            if session_id and session_id != self._session_id:
                self._current = None
                self._session_id = session_id

    def update_from_target(
        self,
        target: DocumentTarget,
        *,
        operation: str,
        last_verified_page: int | None = None,
        observed_page_count: int | None = None,
    ) -> DocumentContext:
        now_m = time.monotonic()
        with self._lock:
            prev_page = (
                self._current.last_verified_page
                if (self._current and self._current.selected_document_id == target.document_id)
                else None
            )
            prev_cnt = (
                self._current.observed_page_count
                if (self._current and self._current.selected_document_id == target.document_id)
                else None
            )
            ctx = DocumentContext(
                session_id=self._session_id,
                selected_document_id=target.document_id,
                root_id=target.root_id,
                relative_path=target.relative_path,
                display_name=target.display_name,
                selected_file_identity=target.file_identity,
                parent_identity=target.parent_identity,
                document_type=target.document_type,
                resolved_root_path=target.resolved_root_path,
                resolved_target_path=target.resolved_target_path,
                last_verified_page=last_verified_page if last_verified_page is not None else prev_page,
                observed_page_count=observed_page_count if observed_page_count is not None else prev_cnt,
                last_operation=operation,
                selected_at_utc=datetime.now(timezone.utc).isoformat(timespec="seconds"),
                expires_at_monotonic=now_m + float(self._ttl_seconds),
            )
            self._current = ctx
            return ctx

    def get_valid(self) -> DocumentContext | None:
        with self._lock:
            if self._current is None:
                return None
            if time.monotonic() > self._current.expires_at_monotonic:
                self._current = None
                return None
            # Verify live object identity & existence on disk
            if not os.path.lexists(self._current.resolved_target_path):
                self._current = None
                return None
            try:
                live_id, _ = inspect_object_identity(self._current.resolved_target_path, expected_entry_type="file")
            except FileMutationError:
                self._current = None
                return None
            if not self._current.selected_file_identity.matches_same_object(live_id):
                self._current = None
                return None
            return self._current

    def invalidate_for_root_or_path(self, *, root_id: str | None = None, relative_path: str | None = None) -> None:
        with self._lock:
            if self._current is None:
                return
            if root_id and self._current.root_id != root_id:
                return
            if relative_path and self._current.relative_path.casefold() != relative_path.casefold():
                return
            self._current = None

    def clear(self) -> bool:
        with self._lock:
            had = self._current is not None
            self._current = None
            return had
