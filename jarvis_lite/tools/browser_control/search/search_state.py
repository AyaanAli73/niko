"""In-memory session-local search context manager (Part 3.2)."""

from __future__ import annotations

import threading
from datetime import datetime, timezone
from typing import Any

from jarvis_lite.tools.browser_control.search.models import SearchSessionState


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class SearchSessionStateManager:
    """Tracks requested, accepted-external, and verified searches within one live session."""

    def __init__(self, *, retain_session_context: bool = True) -> None:
        self._lock = threading.RLock()
        self._retain = bool(retain_session_context)
        self._state = SearchSessionState()

    def set_retention(self, enabled: bool) -> None:
        with self._lock:
            self._retain = bool(enabled)
            if not self._retain:
                self._state.clear()

    def record_requested(self, *, provider_id: str, query: str, browser_mode: str, outcome: str) -> None:
        with self._lock:
            if not self._retain:
                return
            self._state.last_requested_provider = provider_id
            self._state.last_requested_query = query
            self._state.last_requested_mode = browser_mode
            self._state.last_requested_timestamp = _utc_now_iso()
            self._state.last_outcome = outcome

    def record_accepted_external(
        self,
        *,
        provider_id: str,
        query: str,
        browser_mode: str,
        url: str,
        outcome: str,
    ) -> None:
        with self._lock:
            if not self._retain:
                return
            now = _utc_now_iso()
            self._state.last_requested_provider = provider_id
            self._state.last_requested_query = query
            self._state.last_requested_mode = browser_mode
            self._state.last_requested_timestamp = now

            self._state.last_accepted_provider = provider_id
            self._state.last_accepted_query = query
            self._state.last_accepted_mode = browser_mode
            self._state.last_accepted_url = url
            self._state.last_accepted_timestamp = now
            self._state.last_outcome = outcome

    def record_verified(
        self,
        *,
        provider_id: str,
        query: str,
        url: str,
        browser_mode: str,
        session_id: str | None,
        page_id: str | None,
        outcome: str,
    ) -> None:
        with self._lock:
            if not self._retain:
                return
            now = _utc_now_iso()
            self._state.last_requested_provider = provider_id
            self._state.last_requested_query = query
            self._state.last_requested_mode = browser_mode
            self._state.last_requested_timestamp = now

            self._state.last_accepted_provider = provider_id
            self._state.last_accepted_query = query
            self._state.last_accepted_mode = browser_mode
            self._state.last_accepted_url = url
            self._state.last_accepted_timestamp = now

            self._state.last_verified_provider = provider_id
            self._state.last_verified_query = query
            self._state.last_verified_url = url
            self._state.last_verified_mode = browser_mode
            self._state.last_verified_session_id = session_id
            self._state.last_verified_page_id = page_id
            self._state.last_verified_timestamp = now
            self._state.last_outcome = outcome

            self._state.last_per_provider[provider_id] = {
                "provider": provider_id,
                "query": query,
                "url": url,
                "browser_mode": browser_mode,
                "timestamp": now,
            }

    def get_snapshot(self) -> SearchSessionState:
        with self._lock:
            return SearchSessionState(
                last_requested_provider=self._state.last_requested_provider,
                last_requested_query=self._state.last_requested_query,
                last_requested_mode=self._state.last_requested_mode,
                last_requested_timestamp=self._state.last_requested_timestamp,
                last_accepted_provider=self._state.last_accepted_provider,
                last_accepted_query=self._state.last_accepted_query,
                last_accepted_mode=self._state.last_accepted_mode,
                last_accepted_url=self._state.last_accepted_url,
                last_accepted_timestamp=self._state.last_accepted_timestamp,
                last_verified_provider=self._state.last_verified_provider,
                last_verified_query=self._state.last_verified_query,
                last_verified_url=self._state.last_verified_url,
                last_verified_mode=self._state.last_verified_mode,
                last_verified_session_id=self._state.last_verified_session_id,
                last_verified_page_id=self._state.last_verified_page_id,
                last_verified_timestamp=self._state.last_verified_timestamp,
                last_outcome=self._state.last_outcome,
                last_per_provider=dict(self._state.last_per_provider),
            )

    def get_last_verified_for(self, provider_id: str | None = None) -> dict[str, Any] | None:
        with self._lock:
            if provider_id:
                entry = self._state.last_per_provider.get(provider_id.lower())
                return dict(entry) if entry else None
            if self._state.last_verified_provider and self._state.last_verified_query:
                return {
                    "provider": self._state.last_verified_provider,
                    "query": self._state.last_verified_query,
                    "url": self._state.last_verified_url,
                    "browser_mode": self._state.last_verified_mode,
                    "timestamp": self._state.last_verified_timestamp,
                }
            return None

    def get_repeatable_target(self, provider_id: str | None = None) -> tuple[str, str, str] | None:
        """Return (provider_id, query, browser_mode) only from previously verified or accepted searches."""
        with self._lock:
            if provider_id:
                entry = self._state.last_per_provider.get(provider_id.lower())
                if entry:
                    return (
                        str(entry["provider"]),
                        str(entry["query"]),
                        str(entry.get("browser_mode", "managed")),
                    )
                if self._state.last_accepted_provider == provider_id.lower() and self._state.last_accepted_query:
                    return (
                        self._state.last_accepted_provider,
                        self._state.last_accepted_query,
                        self._state.last_accepted_mode or "default",
                    )
                return None

            if self._state.last_verified_provider and self._state.last_verified_query:
                return (
                    self._state.last_verified_provider,
                    self._state.last_verified_query,
                    self._state.last_verified_mode or "managed",
                )
            if self._state.last_accepted_provider and self._state.last_accepted_query:
                return (
                    self._state.last_accepted_provider,
                    self._state.last_accepted_query,
                    self._state.last_accepted_mode or "default",
                )
            return None

    def clear(self) -> None:
        with self._lock:
            self._state.clear()
