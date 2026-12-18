"""Typed data contracts for keyboard and mouse automation (Part 2.3)."""

from __future__ import annotations

import threading
import uuid
from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any


class InputOperation(str, Enum):
    MOUSE_POSITION = "MOUSE_POSITION"
    MOUSE_MOVE = "MOUSE_MOVE"
    MOUSE_MOVE_RELATIVE = "MOUSE_MOVE_RELATIVE"
    MOUSE_CLICK = "MOUSE_CLICK"
    MOUSE_DOUBLE_CLICK = "MOUSE_DOUBLE_CLICK"
    MOUSE_SCROLL = "MOUSE_SCROLL"
    MOUSE_DRAG = "MOUSE_DRAG"
    KEY_PRESS = "KEY_PRESS"
    KEY_SHORTCUT = "KEY_SHORTCUT"
    KEY_REPEAT = "KEY_REPEAT"
    TYPE_TEXT = "TYPE_TEXT"
    STOP_AUTOMATION = "STOP_AUTOMATION"


class MouseButton(str, Enum):
    LEFT = "LEFT"
    RIGHT = "RIGHT"
    MIDDLE = "MIDDLE"


class CoordinateSpace(str, Enum):
    DESKTOP_ABSOLUTE = "DESKTOP_ABSOLUTE"
    RELATIVE = "RELATIVE"
    WINDOW_CLIENT = "WINDOW_CLIENT"


class InputVerificationLevel(str, Enum):
    NOT_EXECUTED = "NOT_EXECUTED"
    INPUT_SUBMITTED = "INPUT_SUBMITTED"
    CURSOR_POSITION_VERIFIED = "CURSOR_POSITION_VERIFIED"
    TARGET_IDENTITY_VERIFIED = "TARGET_IDENTITY_VERIFIED"
    APPLICATION_EFFECT_VERIFIED = "APPLICATION_EFFECT_VERIFIED"
    PARTIALLY_EXECUTED = "PARTIALLY_EXECUTED"
    UNVERIFIED = "UNVERIFIED"


class InputActionStatus(str, Enum):
    SUCCESS_VERIFIED = "SUCCESS_VERIFIED"
    INPUT_SUBMITTED = "INPUT_SUBMITTED"
    PARTIAL_EXECUTION = "PARTIAL_EXECUTION"
    TARGET_NOT_FOUND = "TARGET_NOT_FOUND"
    TARGET_AMBIGUOUS = "TARGET_AMBIGUOUS"
    TARGET_CHANGED = "TARGET_CHANGED"
    TARGET_RESTRICTED = "TARGET_RESTRICTED"
    INVALID_ARGUMENT = "INVALID_ARGUMENT"
    DISABLED = "DISABLED"
    UNSUPPORTED_OPERATION = "UNSUPPORTED_OPERATION"
    PERMISSION_DENIED = "PERMISSION_DENIED"
    NEEDS_CONFIRMATION = "NEEDS_CONFIRMATION"
    EMERGENCY_STOPPED = "EMERGENCY_STOPPED"
    CANCELLED = "CANCELLED"
    TIMEOUT = "TIMEOUT"
    CLEANUP_FAILED = "CLEANUP_FAILED"
    FAILED = "FAILED"
    DRY_RUN_COMPLETED = "DRY_RUN_COMPLETED"


class CleanupStatus(str, Enum):
    NOT_NEEDED = "NOT_NEEDED"
    COMPLETE = "COMPLETE"
    CLEANUP_FAILED = "CLEANUP_FAILED"


@dataclass(frozen=True)
class InputActionRequest:
    """Typed, allowlisted input automation request."""

    operation: InputOperation
    target: str | None = None
    coordinate_space: CoordinateSpace = CoordinateSpace.DESKTOP_ABSOLUTE
    arguments: dict[str, Any] = field(default_factory=dict)
    duration_seconds: float = 0.2
    timeout_seconds: float = 10.0
    dry_run: bool = False
    request_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    session_id: str = ""
    input_source: str = "CLI_INTERACTIVE"
    cancellation_token: threading.Event | None = None


@dataclass(frozen=True)
class InputActionResult:
    """Structured result of an input automation operation (privacy-filtered)."""

    request_id: str
    operation: InputOperation
    target_app_id: str | None
    target_reference: str | None
    status: InputActionStatus
    verification_level: InputVerificationLevel
    safe_message: str
    requested_event_count: int = 0
    submitted_event_count: int = 0
    completed_units: int = 0
    requested_coordinates: dict[str, int] | None = None
    observed_coordinates: dict[str, int] | None = None
    duration_ms: float | None = None
    cancellation_requested: bool = False
    cleanup_status: CleanupStatus = CleanupStatus.NOT_NEEDED
    side_effect_possible: bool = False
    warnings: list[str] = field(default_factory=list)
    error_code: str | None = None

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["operation"] = self.operation.value
        d["status"] = self.status.value
        d["verification_level"] = self.verification_level.value
        d["cleanup_status"] = self.cleanup_status.value
        return d
