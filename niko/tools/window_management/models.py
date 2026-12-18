"""Typed data contracts for Windows window management (Part 2.2)."""

from __future__ import annotations

import threading
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any


class WindowState(str, Enum):
    NORMAL = "NORMAL"
    MINIMIZED = "MINIMIZED"
    MAXIMIZED = "MAXIMIZED"
    HIDDEN = "HIDDEN"
    CLOAKED = "CLOAKED"
    CLOSED = "CLOSED"
    UNKNOWN = "UNKNOWN"


class WindowOperation(str, Enum):
    FOCUS = "FOCUS"
    MINIMIZE = "MINIMIZE"
    MAXIMIZE = "MAXIMIZE"
    RESTORE = "RESTORE"
    MOVE = "MOVE"
    RESIZE = "RESIZE"
    PLACE = "PLACE"
    MOVE_TO_MONITOR = "MOVE_TO_MONITOR"
    CLOSE = "CLOSE"


class PlacementPreset(str, Enum):
    LEFT_HALF = "LEFT_HALF"
    RIGHT_HALF = "RIGHT_HALF"
    CENTER = "CENTER"
    TOP_LEFT = "TOP_LEFT"
    TOP_RIGHT = "TOP_RIGHT"
    BOTTOM_LEFT = "BOTTOM_LEFT"
    BOTTOM_RIGHT = "BOTTOM_RIGHT"


class WindowActionStatus(str, Enum):
    SUCCESS_VERIFIED = "SUCCESS_VERIFIED"
    ALREADY_IN_REQUESTED_STATE = "ALREADY_IN_REQUESTED_STATE"
    ACTION_REQUESTED_UNVERIFIED = "ACTION_REQUESTED_UNVERIFIED"
    TARGET_NOT_FOUND = "TARGET_NOT_FOUND"
    TARGET_AMBIGUOUS = "TARGET_AMBIGUOUS"
    TARGET_STALE = "TARGET_STALE"
    TARGET_RESTRICTED = "TARGET_RESTRICTED"
    INVALID_ARGUMENT = "INVALID_ARGUMENT"
    UNSUPPORTED_OPERATION = "UNSUPPORTED_OPERATION"
    PERMISSION_DENIED = "PERMISSION_DENIED"
    REQUIRES_CONFIRMATION = "REQUIRES_CONFIRMATION"
    WAITING_FOR_USER = "WAITING_FOR_USER"
    TIMEOUT = "TIMEOUT"
    CANCELLED = "CANCELLED"
    FAILED = "FAILED"
    DRY_RUN_COMPLETED = "DRY_RUN_COMPLETED"


@dataclass(frozen=True)
class WindowBounds:
    """Rectangle coordinates in screen space (Win32 virtual-desktop pixels)."""

    left: int
    top: int
    right: int
    bottom: int
    coordinate_space: str = "win32_virtual_screen"

    @property
    def width(self) -> int:
        return self.right - self.left

    @property
    def height(self) -> int:
        return self.bottom - self.top

    def to_dict(self) -> dict[str, Any]:
        return {
            "left": self.left,
            "top": self.top,
            "right": self.right,
            "bottom": self.bottom,
            "width": self.width,
            "height": self.height,
            "coordinate_space": self.coordinate_space,
        }


@dataclass(frozen=True)
class MonitorInfo:
    """Display monitor geometry and work-area information."""

    monitor_id: str  # e.g. "M1", "M2"
    index: int  # 1-based local enumeration index
    hmonitor: int
    is_primary: bool
    bounds: WindowBounds
    work_area: WindowBounds
    dpi_x: int | None = None
    dpi_y: int | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "monitor_id": self.monitor_id,
            "index": self.index,
            "is_primary": self.is_primary,
            "bounds": self.bounds.to_dict(),
            "work_area": self.work_area.to_dict(),
            "dpi_x": self.dpi_x,
            "dpi_y": self.dpi_y,
        }


@dataclass(frozen=True)
class TargetIdentitySnapshot:
    """Ephemeral identity snapshot used to prevent stale-handle or reused-PID races."""

    native_handle: int
    process_id: int
    process_creation_time: float | None
    app_id: str | None
    window_class: str
    observed_monotonic: float


@dataclass(frozen=True)
class WindowInfo:
    """Observed top-level window metadata."""

    window_id: str  # Temporary session selection ID, e.g., "W1"
    native_handle: int
    process_id: int
    process_creation_time: float | None
    app_id: str | None
    app_display_name: str
    title: str
    window_class: str
    state: WindowState
    visible: bool
    foreground: bool
    minimized: bool
    maximized: bool
    cloaked: bool
    bounds: WindowBounds
    monitor_id: str | None = None
    owner_window_id: int = 0
    is_resizable: bool = True
    is_maximizable: bool = True
    manageable: bool = True
    identity_verification_status: str = "verified"
    observation_timestamp: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat(timespec="seconds")
    )
    observed_monotonic: float = 0.0

    def to_identity_snapshot(self) -> TargetIdentitySnapshot:
        return TargetIdentitySnapshot(
            native_handle=self.native_handle,
            process_id=self.process_id,
            process_creation_time=self.process_creation_time,
            app_id=self.app_id,
            window_class=self.window_class,
            observed_monotonic=self.observed_monotonic,
        )

    def to_dict(self, *, include_title: bool = False) -> dict[str, Any]:
        data: dict[str, Any] = {
            "window_id": self.window_id,
            "process_id": self.process_id,
            "app_id": self.app_id,
            "app_display_name": self.app_display_name,
            "state": self.state.value,
            "visible": self.visible,
            "foreground": self.foreground,
            "minimized": self.minimized,
            "maximized": self.maximized,
            "cloaked": self.cloaked,
            "bounds": self.bounds.to_dict(),
            "monitor_id": self.monitor_id,
            "manageable": self.manageable,
            "identity_verification_status": self.identity_verification_status,
            "observation_timestamp": self.observation_timestamp,
        }
        if include_title:
            data["title"] = self.title
        return data


@dataclass(frozen=True)
class WindowActionRequest:
    """Typed, allowlisted request for a window management operation."""

    operation: WindowOperation
    target: str
    arguments: dict[str, Any] = field(default_factory=dict)
    request_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    session_id: str = ""
    dry_run: bool = False
    timeout_seconds: float = 3.0
    input_source: str = "CLI_INTERACTIVE"
    confirmation_reference: str | None = None
    cancellation_token: threading.Event | None = None


@dataclass(frozen=True)
class WindowActionResult:
    """Structured result for any window management action."""

    request_id: str
    operation: WindowOperation
    app_id: str | None
    target_reference: str | None
    status: WindowActionStatus
    message: str
    state_before: str | None = None
    state_after: str | None = None
    requested_bounds: dict[str, Any] | None = None
    observed_bounds: dict[str, Any] | None = None
    verification_evidence: list[str] = field(default_factory=list)
    duration_ms: float | None = None
    warnings: list[str] = field(default_factory=list)
    error_code: str | None = None
    confirmation_required: bool = False
    confirmation_id: str | None = None
    side_effect_possible: bool = False
    candidates: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["operation"] = self.operation.value
        d["status"] = self.status.value
        return d
