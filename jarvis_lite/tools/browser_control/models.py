"""Typed data contracts for browser discovery, profiles, sessions, and navigation."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from enum import Enum
from typing import Any


class BrowserBackendType(str, Enum):
    CHROME_PLAYWRIGHT = "CHROME_PLAYWRIGHT"
    EDGE_PLAYWRIGHT = "EDGE_PLAYWRIGHT"
    WEBBROWSER_FALLBACK = "WEBBROWSER_FALLBACK"


class BrowserMode(str, Enum):
    MANAGED = "managed"
    NORMAL_DEFAULT = "default"


class BrowserProfileMode(str, Enum):
    EPHEMERAL = "ephemeral"
    PERSISTENT = "persistent"


class BrowserSessionStatus(str, Enum):
    NOT_STARTED = "NOT_STARTED"
    STARTING = "STARTING"
    RUNNING = "RUNNING"
    CLOSING = "CLOSING"
    CLOSED = "CLOSED"
    DISCONNECTED = "DISCONNECTED"
    FAILED = "FAILED"


class BrowserVerificationLevel(str, Enum):
    VERIFIED = "VERIFIED"
    REQUESTED_ONLY = "REQUESTED_ONLY"
    PARTIAL = "PARTIAL"
    FAILED = "FAILED"


class BrowserNavigationStatus(str, Enum):
    SUCCESS = "SUCCESS"
    DRY_RUN = "DRY_RUN"
    NAVIGATION_REQUESTED = "NAVIGATION_REQUESTED"
    HTTP_ERROR = "HTTP_ERROR"
    BLOCKED = "BLOCKED"
    FAILED = "FAILED"
    TIMEOUT = "TIMEOUT"
    CANCELLED = "CANCELLED"


@dataclass(frozen=True)
class BrowserBackendInfo:
    """Metadata describing an installed and discovered Windows browser backend."""

    browser_id: str
    display_name: str
    channel: str
    executable_path: str | None
    available: bool
    managed_supported: bool
    discovery_source: str
    warnings: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["warnings"] = list(self.warnings)
        return d


@dataclass(frozen=True)
class BrowserProfileSpec:
    """Validated JARVIS-owned isolated browser profile specification."""

    mode: BrowserProfileMode
    browser_id: str
    profile_dir: str
    ephemeral: bool
    owned_by_jarvis: bool
    created: bool
    lock_file: str | None = None
    warnings: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["mode"] = self.mode.value
        d["warnings"] = list(self.warnings)
        return d


@dataclass(frozen=True)
class BrowserSession:
    """Immutable snapshot of the active or last managed browser session."""

    session_id: str | None
    status: BrowserSessionStatus
    backend: BrowserBackendType | None
    channel: str | None
    executable_path: str | None
    profile_mode: BrowserProfileMode | None
    profile_dir: str | None
    ephemeral: bool
    headless: bool
    browser_pid: int | None
    started_at: str | None
    last_activity_at: str | None
    active_page_id: str | None
    page_count: int
    current_url: str | None
    current_title: str | None

    def to_dict(self) -> dict[str, Any]:
        return {
            "session_id": self.session_id,
            "status": self.status.value,
            "backend": self.backend.value if self.backend else None,
            "channel": self.channel,
            "executable_path": self.executable_path,
            "profile_mode": self.profile_mode.value if self.profile_mode else None,
            "profile_dir": self.profile_dir,
            "ephemeral": self.ephemeral,
            "headless": self.headless,
            "browser_pid": self.browser_pid,
            "started_at": self.started_at,
            "last_activity_at": self.last_activity_at,
            "active_page_id": self.active_page_id,
            "page_count": self.page_count,
            "current_url": self.current_url,
            "current_title": self.current_title,
        }


@dataclass(frozen=True)
class BrowserPageInfo:
    """Observed metadata for a single managed page."""

    page_id: str | None
    url: str | None
    title: str | None
    http_status: int | None
    is_closed: bool
    observed_at: str
    redirected: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class UrlValidationResult:
    """Result of deterministic URL/domain/alias validation and SSRF/scheme screening."""

    valid: bool
    normalized_url: str | None
    resolution_kind: str  # "url", "website_alias", "domain", "rejected"
    host: str | None = None
    port: int | None = None
    scheme: str | None = None
    is_local: bool = False
    warnings: tuple[str, ...] = ()
    error_code: str | None = None
    message: str = ""

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["warnings"] = list(self.warnings)
        return d


@dataclass(frozen=True)
class BrowserLaunchResult:
    """Result of launching (or reusing) a managed Playwright browser session."""

    status: BrowserNavigationStatus
    verification_level: BrowserVerificationLevel
    mode: BrowserMode
    backend: BrowserBackendType | None
    session_id: str | None
    channel: str | None
    executable_path: str | None
    profile_mode: BrowserProfileMode | None
    profile_dir: str | None
    ephemeral: bool
    browser_pid: int | None
    reused_existing: bool = False
    warnings: tuple[str, ...] = ()
    error_code: str | None = None
    message: str = ""
    duration_ms: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status.value,
            "verification_level": self.verification_level.value,
            "mode": self.mode.value,
            "backend": self.backend.value if self.backend else None,
            "session_id": self.session_id,
            "channel": self.channel,
            "executable_path": self.executable_path,
            "profile_mode": self.profile_mode.value if self.profile_mode else None,
            "profile_dir": self.profile_dir,
            "ephemeral": self.ephemeral,
            "browser_pid": self.browser_pid,
            "reused_existing": self.reused_existing,
            "warnings": list(self.warnings),
            "error_code": self.error_code,
            "message": self.message,
            "duration_ms": self.duration_ms,
        }


@dataclass(frozen=True)
class BrowserNavigationResult:
    """Result of navigating to a URL or curated website alias."""

    status: BrowserNavigationStatus
    verification_level: BrowserVerificationLevel
    mode: BrowserMode
    backend: BrowserBackendType | None
    session_id: str | None
    page_id: str | None
    requested_input: str
    resolved_url: str | None
    final_url: str | None
    page_title: str | None
    http_status: int | None
    redirected: bool
    warnings: tuple[str, ...] = ()
    error_code: str | None = None
    message: str = ""
    duration_ms: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status.value,
            "verification_level": self.verification_level.value,
            "mode": self.mode.value,
            "backend": self.backend.value if self.backend else None,
            "session_id": self.session_id,
            "page_id": self.page_id,
            "requested_input": self.requested_input,
            "resolved_url": self.resolved_url,
            "final_url": self.final_url,
            "page_title": self.page_title,
            "http_status": self.http_status,
            "redirected": self.redirected,
            "warnings": list(self.warnings),
            "error_code": self.error_code,
            "message": self.message,
            "duration_ms": self.duration_ms,
        }


@dataclass(frozen=True)
class BrowserCloseResult:
    """Result of gracefully closing the JARVIS-owned managed browser session."""

    status: BrowserNavigationStatus
    closed_session_id: str | None
    cleanup_state: str  # "COMPLETE", "NOT_NEEDED", "CLEANUP_FAILED"
    profile_removed: bool = False
    warnings: tuple[str, ...] = ()
    error_code: str | None = None
    message: str = ""
    duration_ms: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status.value,
            "closed_session_id": self.closed_session_id,
            "cleanup_state": self.cleanup_state,
            "profile_removed": self.profile_removed,
            "warnings": list(self.warnings),
            "error_code": self.error_code,
            "message": self.message,
            "duration_ms": self.duration_ms,
        }
