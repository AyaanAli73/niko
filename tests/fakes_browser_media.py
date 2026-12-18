"""Shared fake Playwright-equivalent browser backend for fast deterministic Part 3.4 tests."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from jarvis_lite.tools.browser_control.backend import (
    BackendHistoryOutput,
    BackendLaunchOutput,
    BackendMediaActionOutput,
    BackendMediaInspectionOutput,
    BackendNavigationOutput,
    BackendTabOperationOutput,
    BackendTabRecord,
)
from jarvis_lite.tools.browser_control.errors import BrowserBlockedTargetError, BrowserSessionError
from jarvis_lite.tools.browser_control.models import (
    BrowserBackendInfo,
    BrowserBackendType,
    BrowserPageInfo,
    BrowserProfileSpec,
)
from jarvis_lite.tools.browser_control.tabs.errors import (
    TabClosedError,
    TabError,
    TabLimitError,
    TabNotFoundError,
)
from jarvis_lite.tools.browser_control.url_validator import validate_redirect_url


@dataclass
class FakeTabState:
    page_id: str
    url: str = "about:blank"
    title: str = ""
    closed: bool = False
    is_popup: bool = False
    opener_page_id: str | None = None
    generation: int = 1
    history: list[tuple[str, str]] = field(default_factory=lambda: [("about:blank", "")])
    history_idx: int = 0
    elements: list[dict[str, Any]] = field(default_factory=list)
    is_youtube_watch: bool = False
    ad_playing: bool = False
    fullscreen_active: bool = False
    focused: bool = True
    player_title: str | None = None


class FakeMultiTabMediaBackend:
    """In-memory deterministic BrowserBackend supporting Part 3.4 multi-tab, history, and media."""

    def __init__(self) -> None:
        self.connected = False
        self.closed = True
        self.session_id: str | None = None
        self.tabs: dict[str, FakeTabState] = {}
        self.order: list[str] = []
        self.active_page_id: str = "P1"
        self.next_seq = 2
        self.max_managed_tabs = 4
        self.popup_policy = "validate_and_register"
        self.block_autoplay = False
        self.fail_fullscreen = False
        self.freeze_progress = False
        self.navigate_changes_tab_on_history = False
        self.block_next_history_redirect = False
        self.actions_executed: list[tuple[str, str, Any]] = []

    def configure_tab_policy(
        self,
        *,
        max_managed_tabs: int = 4,
        popup_policy: str = "validate_and_register",
        allow_local_network: bool = False,
        allow_test_fixture_loopback: bool = False,
    ) -> None:
        self.max_managed_tabs = max_managed_tabs
        self.popup_policy = popup_policy
        _ = (allow_local_network, allow_test_fixture_loopback)

    def launch(
        self,
        *,
        session_id: str,
        backend_info: BrowserBackendInfo,
        profile_spec: BrowserProfileSpec,
        headless: bool,
        launch_timeout_ms: int,
    ) -> BackendLaunchOutput:
        _ = (profile_spec, headless, launch_timeout_ms)
        self.connected = True
        self.closed = False
        self.session_id = session_id
        self.tabs = {"P1": FakeTabState(page_id="P1")}
        self.order = ["P1"]
        self.active_page_id = "P1"
        self.next_seq = 2
        return BackendLaunchOutput(
            session_id=session_id,
            backend_type=(
                BrowserBackendType.EDGE_PLAYWRIGHT
                if backend_info.browser_id == "microsoft_edge"
                else BrowserBackendType.CHROME_PLAYWRIGHT
            ),
            channel=backend_info.channel,
            executable_path=backend_info.executable_path,
            browser_pid=43210,
            page_id="P1",
            current_url="about:blank",
            current_title="",
        )

    def set_tab_elements(
        self,
        page_id: str | None,
        elements: list[dict[str, Any]],
        *,
        url: str = "https://www.youtube.com/watch?v=demo123",
        title: str = "Demo Video - YouTube",
        is_youtube_watch: bool = False,
        ad_playing: bool = False,
        focused: bool = True,
    ) -> None:
        pid = page_id or self.active_page_id
        tab = self.tabs[pid]
        tab.url = url
        tab.title = title
        tab.elements = [dict(el) for el in elements]
        tab.is_youtube_watch = is_youtube_watch
        tab.ad_playing = ad_playing
        tab.focused = focused

    def navigate(
        self,
        *,
        url: str,
        timeout_ms: int,
        allow_local_network: bool,
        allow_test_fixture_loopback: bool,
        cancellation_token: Any = None,
    ) -> BackendNavigationOutput:
        _ = (timeout_ms, allow_local_network, allow_test_fixture_loopback, cancellation_token)
        if not self.connected or self.closed:
            raise BrowserSessionError("No active session", error_code="BROWSER_SESSION_NOT_ACTIVE")
        tab = self.tabs[self.active_page_id]
        title = f"Title for {url.split('/')[-1] or url}"
        tab.history = tab.history[: tab.history_idx + 1]
        tab.history.append((url, title))
        tab.history_idx = len(tab.history) - 1
        tab.url = url
        tab.title = title
        tab.generation += 1
        return BackendNavigationOutput(
            page_id=tab.page_id,
            resolved_url=url,
            final_url=url,
            page_title=title,
            http_status=200,
            redirected=False,
        )

    def _records(self) -> tuple[BackendTabRecord, ...]:
        out: list[BackendTabRecord] = []
        idx = 0
        for pid in self.order:
            t = self.tabs[pid]
            if t.closed:
                continue
            idx += 1
            out.append(
                BackendTabRecord(
                    page_id=t.page_id,
                    index=idx,
                    url=t.url,
                    title=t.title,
                    is_active=(pid == self.active_page_id),
                    is_closed=False,
                    navigation_generation=t.generation,
                    opener_page_id=t.opener_page_id,
                    is_popup=t.is_popup,
                )
            )
        return tuple(out)

    def list_tabs(self) -> BackendTabOperationOutput:
        if not self.connected or self.closed:
            raise BrowserSessionError("No active session", error_code="BROWSER_SESSION_NOT_ACTIVE")
        return BackendTabOperationOutput(
            active_page_id=self.active_page_id,
            target_page_id=self.active_page_id,
            tabs=self._records(),
        )

    def new_tab(
        self,
        *,
        url: str | None = None,
        select: bool = True,
        max_tabs: int = 4,
        timeout_ms: int = 15000,
        allow_local_network: bool = False,
        allow_test_fixture_loopback: bool = False,
        cancellation_token: Any = None,
    ) -> BackendTabOperationOutput:
        _ = (timeout_ms, allow_local_network, allow_test_fixture_loopback, cancellation_token)
        open_tabs = self._records()
        if len(open_tabs) >= max_tabs:
            raise TabLimitError("Tab limit reached", error_code="TAB_LIMIT_REACHED")
        pid = f"P{self.next_seq}"
        self.next_seq += 1
        u = url or "about:blank"
        t = f"Page {pid}" if not url else f"Tab {u.split('/')[-1] or u}"
        self.tabs[pid] = FakeTabState(
            page_id=pid,
            url=u,
            title=t,
            opener_page_id=self.active_page_id,
            history=[(u, t)],
            history_idx=0,
        )
        self.order.append(pid)
        if select:
            self.active_page_id = pid
        return BackendTabOperationOutput(
            active_page_id=self.active_page_id,
            target_page_id=pid,
            tabs=self._records(),
        )

    def select_tab(self, *, page_id: str) -> BackendTabOperationOutput:
        if page_id not in self.tabs:
            raise TabNotFoundError(f"Tab '{page_id}' not found", error_code="TAB_NOT_FOUND")
        if self.tabs[page_id].closed:
            raise TabClosedError(f"Tab '{page_id}' closed", error_code="TAB_CLOSED")
        self.active_page_id = page_id
        return BackendTabOperationOutput(
            active_page_id=self.active_page_id,
            target_page_id=page_id,
            tabs=self._records(),
        )

    def close_tab(self, *, page_id: str, allow_close_last: bool = False) -> BackendTabOperationOutput:
        if page_id not in self.tabs:
            raise TabNotFoundError(f"Tab '{page_id}' not found", error_code="TAB_NOT_FOUND")
        t = self.tabs[page_id]
        if t.closed:
            raise TabClosedError(f"Tab '{page_id}' closed", error_code="TAB_CLOSED")
        open_now = self._records()
        if len(open_now) <= 1 and not allow_close_last:
            raise TabError("Cannot close last tab", error_code="TAB_OPERATION_DISABLED")
        t.closed = True
        remaining = self._records()
        if remaining and self.active_page_id == page_id:
            self.active_page_id = remaining[-1].page_id
        return BackendTabOperationOutput(
            active_page_id=self.active_page_id if remaining else None,
            target_page_id=page_id,
            tabs=remaining,
            closed_page_id=page_id,
        )

    def history_navigate(
        self,
        *,
        direction: str,
        page_id: str | None = None,
        timeout_ms: int = 15000,
        allow_local_network: bool = False,
        allow_test_fixture_loopback: bool = False,
        cancellation_token: Any = None,
    ) -> BackendHistoryOutput:
        _ = (timeout_ms, cancellation_token)
        pid = page_id or self.active_page_id
        tab = self.tabs[pid]
        prev_url = tab.url
        prev_gen = tab.generation
        if self.block_next_history_redirect:
            self.block_next_history_redirect = False
            v = validate_redirect_url(
                "http://169.254.169.254/latest",
                allow_local_network=allow_local_network,
                allow_test_fixture_loopback=allow_test_fixture_loopback,
            )
            raise BrowserBlockedTargetError(v.message, error_code="HISTORY_REDIRECT_BLOCKED")
        navigated = False
        if direction == "back":
            if tab.history_idx > 0:
                tab.history_idx -= 1
                tab.url, tab.title = tab.history[tab.history_idx]
                tab.generation += 1
                navigated = True
        elif direction == "forward":
            if tab.history_idx + 1 < len(tab.history):
                tab.history_idx += 1
                tab.url, tab.title = tab.history[tab.history_idx]
                tab.generation += 1
                navigated = True
        else:
            tab.generation += 1
            navigated = True
        return BackendHistoryOutput(
            page_id=pid,
            direction=direction,
            previous_url=prev_url,
            current_url=tab.url,
            current_title=tab.title,
            previous_generation=prev_gen,
            current_generation=tab.generation,
            navigated=navigated,
            http_status=200 if navigated else None,
        )

    def inspect_media_elements(self, *, page_id: str | None = None) -> BackendMediaInspectionOutput:
        pid = page_id or self.active_page_id
        if pid not in self.tabs:
            raise TabNotFoundError(f"Tab '{pid}' not found", error_code="TAB_NOT_FOUND")
        tab = self.tabs[pid]
        if tab.closed:
            raise TabClosedError(f"Tab '{pid}' closed", error_code="TAB_CLOSED")
        # Simulate playing clock advancement cleanly unless frozen or ad/paused
        for el in tab.elements:
            if not el.get("paused", True) and not el.get("ended", False) and not self.freeze_progress and el.get("ready_state", 4) >= 3:
                rate = float(el.get("playback_rate", 1.0))
                el["current_time_seconds"] = float(el.get("current_time_seconds", 0.0)) + 0.35 * rate
        host = tab.url.split("//", 1)[-1].split("/", 1)[0].split(":", 1)[0].lower() if "://" in tab.url else None
        return BackendMediaInspectionOutput(
            page_id=pid,
            navigation_generation=tab.generation,
            page_url=tab.url,
            page_title=tab.title,
            url_host=host,
            is_youtube_watch=tab.is_youtube_watch,
            ad_playing=tab.ad_playing,
            fullscreen_active=tab.fullscreen_active,
            focused=tab.focused,
            player_title=tab.player_title,
            elements=tuple(dict(e) for e in tab.elements),
        )

    def execute_media_action(
        self,
        *,
        page_id: str | None = None,
        action: str,
        media_index: int = 0,
        value: float | bool | None = None,
        prefer_selector: str | None = None,
        timeout_ms: int = 5000,
    ) -> BackendMediaActionOutput:
        _ = timeout_ms
        pid = page_id or self.active_page_id
        tab = self.tabs[pid]
        self.actions_executed.append((pid, action, value))
        if media_index >= len(tab.elements) and action != "exit_fullscreen":
            return BackendMediaActionOutput(
                page_id=pid,
                navigation_generation=tab.generation,
                action=action,
                executed=False,
                method="fake_dom",
                error_name="MEDIA_PLAYER_NOT_FOUND",
                error_message="Element missing",
                inspection=self.inspect_media_elements(page_id=pid),
            )
        el = tab.elements[media_index] if media_index < len(tab.elements) else {}
        if action == "play":
            if self.block_autoplay:
                return BackendMediaActionOutput(
                    page_id=pid,
                    navigation_generation=tab.generation,
                    action=action,
                    executed=False,
                    method="fake_dom",
                    error_name="NotAllowedError",
                    error_message="play() blocked without user gesture",
                    inspection=self.inspect_media_elements(page_id=pid),
                )
            el["paused"] = False
            el["ended"] = False
        elif action == "pause":
            el["paused"] = True
        elif action == "set_volume":
            el["volume_percent"] = int(value or 0)
        elif action == "mute":
            el["muted"] = True
        elif action == "unmute":
            el["muted"] = False
        elif action == "seek_to":
            el["current_time_seconds"] = float(value or 0.0)
        elif action == "set_speed":
            el["playback_rate"] = float(value or 1.0)
        elif action == "enter_fullscreen":
            if self.fail_fullscreen:
                return BackendMediaActionOutput(
                    page_id=pid,
                    navigation_generation=tab.generation,
                    action=action,
                    executed=False,
                    method="fake_dom",
                    error_name="SecurityError",
                    error_message="Fullscreen denied",
                    inspection=self.inspect_media_elements(page_id=pid),
                )
            tab.fullscreen_active = True
            el["fullscreen"] = True
        elif action == "exit_fullscreen":
            tab.fullscreen_active = False
            for item in tab.elements:
                item["fullscreen"] = False

        return BackendMediaActionOutput(
            page_id=pid,
            navigation_generation=tab.generation,
            action=action,
            executed=True,
            method=f"semantic_click:{prefer_selector}" if prefer_selector else "fake_dom",
            inspection=self.inspect_media_elements(page_id=pid),
        )

    def get_page_info(self) -> BrowserPageInfo:
        t = self.tabs[self.active_page_id]
        return BrowserPageInfo(
            page_id=t.page_id,
            url=t.url,
            title=t.title,
            http_status=200,
            is_closed=t.closed,
            observed_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        )

    def is_connected(self) -> bool:
        return self.connected and not self.closed

    def close(self) -> tuple[bool, list[str]]:
        self.connected = False
        self.closed = True
        return True, []
