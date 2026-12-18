"""Typed data contracts for managed browser tabs and navigation history (Phase 03, Part 3.4)."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from enum import Enum
from typing import Any

from jarvis_lite.tools.browser_control.models import BrowserVerificationLevel


class TabLifecycleState(str, Enum):
    ACTIVE = "ACTIVE"
    OPEN_INACTIVE = "OPEN_INACTIVE"
    CLOSED = "CLOSED"
    POPUP_MANAGED = "POPUP_MANAGED"


class TabOperationStatus(str, Enum):
    SUCCESS = "SUCCESS"
    DRY_RUN = "DRY_RUN"
    CONFIRMATION_REQUIRED = "CONFIRMATION_REQUIRED"
    BLOCKED = "BLOCKED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"
    TIMEOUT = "TIMEOUT"


class HistoryDirection(str, Enum):
    BACK = "back"
    FORWARD = "forward"
    RELOAD = "reload"


@dataclass(frozen=True)
class BrowserTabInfo:
    """Snapshot of a single JARVIS-managed browser tab."""

    page_id: str
    index: int
    url: str | None
    title: str | None
    url_host: str | None
    is_active: bool
    is_closed: bool
    lifecycle_state: TabLifecycleState
    navigation_generation: int
    opener_page_id: str | None = None
    is_popup: bool = False
    media_detected: bool | None = None
    observed_at: str = ""

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["lifecycle_state"] = self.lifecycle_state.value
        return d


@dataclass(frozen=True)
class TabActionResult:
    """Canonical result for browser tab listing, creation, selection, and closing."""

    status: TabOperationStatus
    verification_level: BrowserVerificationLevel
    operation: str
    session_id: str | None
    active_page_id: str | None
    target_page_id: str | None
    tab_count: int
    tabs: tuple[BrowserTabInfo, ...] = ()
    selected_tab: BrowserTabInfo | None = None
    closed_page_id: str | None = None
    requires_confirmation: bool = False
    error_code: str | None = None
    message: str = ""
    warnings: tuple[str, ...] = ()
    duration_ms: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status.value,
            "verification_level": self.verification_level.value,
            "operation": self.operation,
            "session_id": self.session_id,
            "active_page_id": self.active_page_id,
            "target_page_id": self.target_page_id,
            "tab_count": self.tab_count,
            "tabs": [t.to_dict() for t in self.tabs],
            "selected_tab": self.selected_tab.to_dict() if self.selected_tab else None,
            "closed_page_id": self.closed_page_id,
            "requires_confirmation": self.requires_confirmation,
            "error_code": self.error_code,
            "message": self.message,
            "warnings": list(self.warnings),
            "duration_ms": self.duration_ms,
        }


@dataclass(frozen=True)
class HistoryNavigationResult:
    """Canonical result for browser back, forward, and reload history operations."""

    status: TabOperationStatus
    verification_level: BrowserVerificationLevel
    direction: HistoryDirection
    session_id: str | None
    page_id: str | None
    previous_url: str | None
    current_url: str | None
    current_title: str | None
    previous_generation: int
    current_generation: int
    navigated: bool
    http_status: int | None = None
    error_code: str | None = None
    message: str = ""
    warnings: tuple[str, ...] = ()
    duration_ms: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status.value,
            "verification_level": self.verification_level.value,
            "direction": self.direction.value,
            "session_id": self.session_id,
            "page_id": self.page_id,
            "previous_url": self.previous_url,
            "current_url": self.current_url,
            "current_title": self.current_title,
            "previous_generation": self.previous_generation,
            "current_generation": self.current_generation,
            "navigated": self.navigated,
            "http_status": self.http_status,
            "error_code": self.error_code,
            "message": self.message,
            "warnings": list(self.warnings),
            "duration_ms": self.duration_ms,
        }
