"""Abstract backend interface for managed and fallback browser implementations."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol

from jarvis_lite.tools.browser_control.models import (
    BrowserBackendInfo,
    BrowserBackendType,
    BrowserPageInfo,
    BrowserProfileSpec,
)


@dataclass(frozen=True)
class BackendLaunchOutput:
    session_id: str
    backend_type: BrowserBackendType
    channel: str
    executable_path: str | None
    browser_pid: int | None
    page_id: str
    current_url: str | None
    current_title: str | None
    warnings: tuple[str, ...] = ()


@dataclass(frozen=True)
class BackendNavigationOutput:
    page_id: str
    resolved_url: str
    final_url: str | None
    page_title: str | None
    http_status: int | None
    redirected: bool
    warnings: tuple[str, ...] = ()


@dataclass(frozen=True)
class BackendTabRecord:
    page_id: str
    index: int
    url: str | None
    title: str | None
    is_active: bool
    is_closed: bool
    navigation_generation: int
    opener_page_id: str | None = None
    is_popup: bool = False


@dataclass(frozen=True)
class BackendTabOperationOutput:
    active_page_id: str | None
    target_page_id: str | None
    tabs: tuple[BackendTabRecord, ...]
    closed_page_id: str | None = None
    warnings: tuple[str, ...] = ()


@dataclass(frozen=True)
class BackendHistoryOutput:
    page_id: str
    direction: str
    previous_url: str | None
    current_url: str | None
    current_title: str | None
    previous_generation: int
    current_generation: int
    navigated: bool
    http_status: int | None = None
    warnings: tuple[str, ...] = ()


@dataclass(frozen=True)
class BackendMediaInspectionOutput:
    page_id: str
    navigation_generation: int
    page_url: str
    page_title: str
    url_host: str | None
    is_youtube_watch: bool
    ad_playing: bool
    fullscreen_active: bool
    focused: bool
    player_title: str | None
    elements: tuple[dict[str, Any], ...]
    warnings: tuple[str, ...] = ()


@dataclass(frozen=True)
class BackendMediaActionOutput:
    page_id: str
    navigation_generation: int
    action: str
    executed: bool
    method: str
    error_name: str | None = None
    error_message: str | None = None
    inspection: BackendMediaInspectionOutput | None = None
    warnings: tuple[str, ...] = ()


class BrowserBackend(Protocol):
    """Protocol implemented by managed Playwright backends for testing and runtime execution."""

    def launch(
        self,
        *,
        session_id: str,
        backend_info: BrowserBackendInfo,
        profile_spec: BrowserProfileSpec,
        headless: bool,
        launch_timeout_ms: int,
    ) -> BackendLaunchOutput: ...

    def navigate(
        self,
        *,
        url: str,
        timeout_ms: int,
        allow_local_network: bool,
        allow_test_fixture_loopback: bool,
        cancellation_token: Any = None,
    ) -> BackendNavigationOutput: ...

    def get_page_info(self) -> BrowserPageInfo: ...

    def is_connected(self) -> bool: ...

    def close(self) -> tuple[bool, list[str]]: ...
