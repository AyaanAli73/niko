"""Single-session lifecycle tracker for JARVIS-owned managed browser instances."""

from __future__ import annotations

import threading
import uuid
from datetime import datetime, timezone

from jarvis_lite.tools.browser_control.backend import (
    BackendLaunchOutput,
    BackendTabRecord,
    BrowserBackend,
)
from jarvis_lite.tools.browser_control.models import (
    BrowserBackendType,
    BrowserProfileSpec,
    BrowserSession,
    BrowserSessionStatus,
)


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class BrowserSessionManager:
    """Thread-safe coordinator owning at most one active managed browser session."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._status: BrowserSessionStatus = BrowserSessionStatus.NOT_STARTED
        self._session_id: str | None = None
        self._backend: BrowserBackend | None = None
        self._backend_type: BrowserBackendType | None = None
        self._channel: str | None = None
        self._executable_path: str | None = None
        self._profile_spec: BrowserProfileSpec | None = None
        self._headless: bool = False
        self._browser_pid: int | None = None
        self._started_at: str | None = None
        self._last_activity_at: str | None = None
        self._active_page_id: str | None = None
        self._current_url: str | None = None
        self._current_title: str | None = None
        self._page_count: int = 0
        self._navigation_generation: int = 0
        self._tabs: tuple[BackendTabRecord, ...] = ()
        self._last_tab_snapshot_generation: int = 0
        self._last_media_state: dict[str, object] | None = None

    def new_session_id(self) -> str:
        return f"bsess_{uuid.uuid4().hex[:12]}"

    @property
    def lock(self) -> threading.RLock:
        return self._lock

    def begin_starting(self) -> None:
        with self._lock:
            self._status = BrowserSessionStatus.STARTING

    def mark_failed(self) -> None:
        with self._lock:
            self._status = BrowserSessionStatus.FAILED
            self._backend = None

    def register_running(
        self,
        *,
        backend: BrowserBackend,
        launch_output: BackendLaunchOutput,
        profile_spec: BrowserProfileSpec,
        headless: bool,
    ) -> BrowserSession:
        with self._lock:
            now = _utc_now_iso()
            self._status = BrowserSessionStatus.RUNNING
            self._session_id = launch_output.session_id
            self._backend = backend
            self._backend_type = launch_output.backend_type
            self._channel = launch_output.channel
            self._executable_path = launch_output.executable_path
            self._profile_spec = profile_spec
            self._headless = headless
            self._browser_pid = launch_output.browser_pid
            self._started_at = now
            self._last_activity_at = now
            self._active_page_id = launch_output.page_id
            self._current_url = launch_output.current_url
            self._current_title = launch_output.current_title
            self._page_count = 1
            self._navigation_generation = 1
            self._last_tab_snapshot_generation = 1
            self._tabs = (
                BackendTabRecord(
                    page_id=launch_output.page_id,
                    index=1,
                    url=launch_output.current_url,
                    title=launch_output.current_title,
                    is_active=True,
                    is_closed=False,
                    navigation_generation=1,
                ),
            )
            self._last_media_state = None
            return self.get_snapshot()

    def update_page_state(
        self,
        *,
        page_id: str | None,
        url: str | None,
        title: str | None,
        bump_generation: bool = False,
    ) -> None:
        with self._lock:
            self._last_activity_at = _utc_now_iso()
            if page_id:
                self._active_page_id = page_id
            if url is not None:
                if url != self._current_url or bump_generation:
                    self._navigation_generation += 1
                    self._last_media_state = None
                self._current_url = url
            if title is not None:
                self._current_title = title

    def sync_tabs(
        self,
        *,
        tabs: tuple[BackendTabRecord, ...],
        active_page_id: str | None,
    ) -> None:
        with self._lock:
            self._last_activity_at = _utc_now_iso()
            self._tabs = tabs
            open_tabs = [t for t in tabs if not t.is_closed]
            self._page_count = len(open_tabs)
            self._last_tab_snapshot_generation += 1
            if active_page_id:
                self._active_page_id = active_page_id
            for t in open_tabs:
                if t.page_id == self._active_page_id:
                    self._current_url = t.url
                    self._current_title = t.title
                    break

    def get_navigation_generation(self) -> int:
        with self._lock:
            return self._navigation_generation

    def get_tab_snapshot_generation(self) -> int:
        with self._lock:
            return self._last_tab_snapshot_generation

    def get_cached_tabs(self) -> tuple[BackendTabRecord, ...]:
        with self._lock:
            return self._tabs

    def set_last_media_state(self, state: dict[str, object] | None) -> None:
        with self._lock:
            self._last_media_state = state

    def get_last_media_state(self) -> dict[str, object] | None:
        with self._lock:
            return self._last_media_state

    def get_active_backend(self) -> BrowserBackend | None:
        with self._lock:
            if self._status != BrowserSessionStatus.RUNNING or self._backend is None:
                return None
            return self._backend

    def get_profile_spec(self) -> BrowserProfileSpec | None:
        with self._lock:
            return self._profile_spec

    def check_liveness(self) -> bool:
        """Probe backend connectivity and mark DISCONNECTED if externally closed."""
        with self._lock:
            if self._status != BrowserSessionStatus.RUNNING or self._backend is None:
                return False
            if self._backend.is_connected():
                return True
            self._status = BrowserSessionStatus.DISCONNECTED
            return False

    def mark_closing(self) -> tuple[BrowserBackend | None, BrowserProfileSpec | None, str | None]:
        with self._lock:
            backend = self._backend
            profile = self._profile_spec
            sid = self._session_id
            if backend is not None or self._status == BrowserSessionStatus.RUNNING:
                self._status = BrowserSessionStatus.CLOSING
            return backend, profile, sid

    def finish_closed(self, *, cleanup_failed: bool = False) -> None:
        with self._lock:
            self._backend = None
            self._profile_spec = None
            self._active_page_id = None
            self._browser_pid = None
            self._page_count = 0
            self._tabs = ()
            self._last_media_state = None
            self._status = (
                BrowserSessionStatus.FAILED if cleanup_failed else BrowserSessionStatus.CLOSED
            )

    def get_snapshot(self) -> BrowserSession:
        with self._lock:
            pspec = self._profile_spec
            resolved_count = (
                self._page_count
                if self._status == BrowserSessionStatus.RUNNING and self._page_count > 0
                else (1 if (self._status == BrowserSessionStatus.RUNNING and self._active_page_id) else 0)
            )
            return BrowserSession(
                session_id=self._session_id,
                status=self._status,
                backend=self._backend_type,
                channel=self._channel,
                executable_path=self._executable_path,
                profile_mode=pspec.mode if pspec else None,
                profile_dir=pspec.profile_dir if pspec else None,
                ephemeral=pspec.ephemeral if pspec else True,
                headless=self._headless,
                browser_pid=self._browser_pid,
                started_at=self._started_at,
                last_activity_at=self._last_activity_at,
                active_page_id=self._active_page_id,
                page_count=resolved_count,
                current_url=self._current_url,
                current_title=self._current_title,
            )

    def reset_for_new_session(self) -> None:
        with self._lock:
            if self._status in {BrowserSessionStatus.DISCONNECTED, BrowserSessionStatus.FAILED, BrowserSessionStatus.CLOSED}:
                self._backend = None
                self._profile_spec = None
                self._active_page_id = None
                self._browser_pid = None
