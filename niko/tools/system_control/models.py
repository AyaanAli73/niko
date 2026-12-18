"""Typed data contracts for Windows system controls (Phase 02, Part 2.4)."""

from __future__ import annotations

import threading
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class SystemControlOperation(str, Enum):
    AUDIO_GET_VOLUME = "AUDIO_GET_VOLUME"
    AUDIO_SET_VOLUME = "AUDIO_SET_VOLUME"
    AUDIO_INCREASE_VOLUME = "AUDIO_INCREASE_VOLUME"
    AUDIO_DECREASE_VOLUME = "AUDIO_DECREASE_VOLUME"
    AUDIO_GET_MUTE = "AUDIO_GET_MUTE"
    AUDIO_MUTE = "AUDIO_MUTE"
    AUDIO_UNMUTE = "AUDIO_UNMUTE"
    AUDIO_LIST_DEVICES = "AUDIO_LIST_DEVICES"
    DISPLAY_LIST = "DISPLAY_LIST"
    DISPLAY_GET_BRIGHTNESS = "DISPLAY_GET_BRIGHTNESS"
    DISPLAY_SET_BRIGHTNESS = "DISPLAY_SET_BRIGHTNESS"
    DISPLAY_INCREASE_BRIGHTNESS = "DISPLAY_INCREASE_BRIGHTNESS"
    DISPLAY_DECREASE_BRIGHTNESS = "DISPLAY_DECREASE_BRIGHTNESS"
    BATTERY_STATUS = "BATTERY_STATUS"
    POWER_STATUS = "POWER_STATUS"
    MEDIA_STATUS = "MEDIA_STATUS"
    MEDIA_PLAY = "MEDIA_PLAY"
    MEDIA_PAUSE = "MEDIA_PAUSE"
    MEDIA_NEXT = "MEDIA_NEXT"
    MEDIA_PREVIOUS = "MEDIA_PREVIOUS"
    POWER_LOCK = "POWER_LOCK"
    POWER_SLEEP = "POWER_SLEEP"
    POWER_HIBERNATE = "POWER_HIBERNATE"
    POWER_SHUTDOWN = "POWER_SHUTDOWN"
    POWER_RESTART = "POWER_RESTART"
    POWER_SIGN_OUT = "POWER_SIGN_OUT"


class SystemControlStatus(str, Enum):
    SUCCESS_VERIFIED = "SUCCESS_VERIFIED"
    ALREADY_IN_REQUESTED_STATE = "ALREADY_IN_REQUESTED_STATE"
    ADJUSTED_VALUE_VERIFIED = "ADJUSTED_VALUE_VERIFIED"
    ACTION_REQUESTED_UNVERIFIED = "ACTION_REQUESTED_UNVERIFIED"
    DEVICE_NOT_FOUND = "DEVICE_NOT_FOUND"
    TARGET_CHANGED = "TARGET_CHANGED"
    DEVICE_UNAVAILABLE = "DEVICE_UNAVAILABLE"
    UNSUPPORTED_OPERATION = "UNSUPPORTED_OPERATION"
    INVALID_ARGUMENT = "INVALID_ARGUMENT"
    FEATURE_DISABLED = "FEATURE_DISABLED"
    PERMISSION_DENIED = "PERMISSION_DENIED"
    REQUIRES_CONFIRMATION = "REQUIRES_CONFIRMATION"
    CONFIRMATION_EXPIRED = "CONFIRMATION_EXPIRED"
    CANCELLED = "CANCELLED"
    TIMEOUT = "TIMEOUT"
    DRY_RUN_COMPLETED = "DRY_RUN_COMPLETED"
    FAILED = "FAILED"


class SystemVerificationLevel(str, Enum):
    STATE_READBACK_VERIFIED = "STATE_READBACK_VERIFIED"
    ADJUSTED_STATE_VERIFIED = "ADJUSTED_STATE_VERIFIED"
    REQUEST_ACCEPTED = "REQUEST_ACCEPTED"
    UNVERIFIED = "UNVERIFIED"
    NOT_EXECUTED = "NOT_EXECUTED"


class AudioEndpointState(str, Enum):
    ACTIVE = "ACTIVE"
    DISABLED = "DISABLED"
    DISCONNECTED = "DISCONNECTED"
    NOT_PRESENT = "NOT_PRESENT"
    UNKNOWN = "UNKNOWN"


class DisplayBackendType(str, Enum):
    WINDOWS_WMI = "WINDOWS_WMI"
    WINDOWS_DXVA2 = "WINDOWS_DXVA2"
    UNSUPPORTED = "UNSUPPORTED"


class PowerSourceType(str, Enum):
    AC_POWER = "AC_POWER"
    BATTERY_POWER = "BATTERY_POWER"
    UNKNOWN = "UNKNOWN"


@dataclass(frozen=True)
class AudioEndpointInfo:
    endpoint_reference: str
    display_name: str
    direction: str  # "playback"
    role: str  # "multimedia" | "unknown"
    state: AudioEndpointState
    is_default: bool
    supports_volume: bool
    supports_mute: bool
    volume_scalar: float | None
    volume_percent: int | float | None
    muted: bool | None
    observed_at: str = field(default_factory=utc_now_iso)

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["state"] = self.state.value
        return d


@dataclass(frozen=True)
class DisplayBrightnessInfo:
    display_reference: str
    display_name: str
    backend: DisplayBackendType
    supported: bool
    current_brightness_percent: int | None
    supported_levels: tuple[int, ...] | None = None
    minimum_value: int | None = None
    maximum_value: int | None = None
    monitor_reference: str | None = None
    observed_at: str = field(default_factory=utc_now_iso)
    warnings: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["backend"] = self.backend.value
        if self.supported_levels is not None:
            d["supported_levels"] = list(self.supported_levels)
        d["warnings"] = list(self.warnings)
        return d


@dataclass(frozen=True)
class BatteryStatus:
    battery_present: bool
    percentage: int | None
    power_plugged: bool | None
    power_source: PowerSourceType
    charging_state: str  # "charging", "not_charging", "no_battery", "unknown"
    battery_saver_active: bool | None
    estimated_seconds_remaining: int | None
    estimate_available: bool
    observed_at: str = field(default_factory=utc_now_iso)

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["power_source"] = self.power_source.value
        return d


@dataclass(frozen=True)
class MediaSessionInfo:
    session_id: str
    app_id: str
    display_name: str
    playback_status: str
    supports_play: bool
    supports_pause: bool
    supports_next: bool
    supports_previous: bool

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class SystemControlRequest:
    """Typed, allowlisted system control request."""

    operation: SystemControlOperation
    target_device: str | None = None
    arguments: dict[str, Any] = field(default_factory=dict)
    dry_run: bool = False
    timeout_seconds: float = 3.0
    input_source: str = "CLI_INTERACTIVE"
    confirmation_reference: str | None = None
    session_id: str = ""
    request_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    cancellation_token: threading.Event | None = None


@dataclass(frozen=True)
class SystemControlResult:
    """Structured result for any Part 2.4 system operation."""

    request_id: str
    operation: SystemControlOperation
    target_reference: str | None
    status: SystemControlStatus
    verification_level: SystemVerificationLevel
    safe_message: str
    requested_value: Any = None
    observed_value_before: Any = None
    observed_value_after: Any = None
    muted: bool | None = None
    duration_ms: float = 0.0
    confirmation_required: bool = False
    confirmation_reference: str | None = None
    side_effect_possible: bool = False
    details: dict[str, Any] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    error_code: str | None = None

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["operation"] = self.operation.value
        d["status"] = self.status.value
        d["verification_level"] = self.verification_level.value
        return d
