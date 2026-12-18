"""Typed data contracts for application registry, discovery, and launching."""

from __future__ import annotations

import threading
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any


class ApplicationCategory(str, Enum):
    BROWSER = "BROWSER"
    DEVELOPMENT = "DEVELOPMENT"
    PRODUCTIVITY = "PRODUCTIVITY"
    SYSTEM_UTILITY = "SYSTEM_UTILITY"
    FILE_MANAGER = "FILE_MANAGER"
    MEDIA = "MEDIA"
    COMMUNICATION = "COMMUNICATION"
    CUSTOM = "CUSTOM"


class LaunchMethod(str, Enum):
    DIRECT_EXECUTABLE = "DIRECT_EXECUTABLE"
    FIXED_WINDOWS_BROKER = "FIXED_WINDOWS_BROKER"
    PACKAGED_APP_ACTIVATION = "PACKAGED_APP_ACTIVATION"


class DiscoveryAvailability(str, Enum):
    AVAILABLE = "AVAILABLE"
    NOT_INSTALLED = "NOT_INSTALLED"
    NOT_FOUND = "NOT_FOUND"
    DISABLED = "DISABLED"
    UNSUPPORTED = "UNSUPPORTED"
    INVALID_TARGET = "INVALID_TARGET"
    UNKNOWN = "UNKNOWN"


class ApplicationLaunchStatus(str, Enum):
    LAUNCHED_VERIFIED = "LAUNCHED_VERIFIED"
    ALREADY_RUNNING_VERIFIED = "ALREADY_RUNNING_VERIFIED"
    ACTIVATION_REQUESTED = "ACTIVATION_REQUESTED"
    RUNNING_NO_WINDOW_VERIFIED = "RUNNING_NO_WINDOW_VERIFIED"
    LAUNCH_UNVERIFIED = "LAUNCH_UNVERIFIED"
    DRY_RUN_VALID = "DRY_RUN_VALID"
    NOT_INSTALLED = "NOT_INSTALLED"
    INVALID_APPLICATION = "INVALID_APPLICATION"
    DISABLED = "DISABLED"
    PERMISSION_DENIED = "PERMISSION_DENIED"
    UNSAFE_TARGET = "UNSAFE_TARGET"
    UNSUPPORTED_PLATFORM = "UNSUPPORTED_PLATFORM"
    RESOURCE_DEFERRED = "RESOURCE_DEFERRED"
    TIMEOUT = "TIMEOUT"
    CANCELLED = "CANCELLED"
    FAILED = "FAILED"


class ExistingInstancePolicy(str, Enum):
    REUSE_OR_REPORT_EXISTING = "reuse_or_report_existing"
    LAUNCH_IF_NOT_RUNNING = "launch_if_not_running"
    REQUEST_NEW_INSTANCE_IF_SUPPORTED = "request_new_instance_if_supported"


@dataclass(frozen=True)
class ApplicationDefinition:
    """Static definition of a supported Windows application."""

    app_id: str
    display_name: str
    category: ApplicationCategory
    aliases: tuple[str, ...]
    expected_executable_names: tuple[str, ...]
    expected_process_names: tuple[str, ...]
    candidate_paths: tuple[str, ...] = ()
    app_paths_keys: tuple[str, ...] = ()
    approved_launch_methods: tuple[LaunchMethod, ...] = (LaunchMethod.DIRECT_EXECUTABLE,)
    default_arguments: tuple[str, ...] = ()
    packaged_aumid: str | None = None
    broker_target_uri: str | None = None
    supported_platforms: tuple[str, ...] = ("Windows",)
    risk_level: str = "LOW"
    enabled: bool = True
    is_essential: bool = True
    verify_window: bool = True

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["category"] = self.category.value
        d["approved_launch_methods"] = [m.value for m in self.approved_launch_methods]
        return d


@dataclass(frozen=True)
class ApplicationDiscoveryResult:
    """Runtime discovery outcome for an ApplicationDefinition."""

    app_id: str
    availability: DiscoveryAvailability
    launch_method: LaunchMethod | None = None
    executable_path: str | None = None
    packaged_app_id: str | None = None
    discovery_source: str = "none"
    expected_process_names: tuple[str, ...] = ()
    verification_status: str = "unvalidated"
    warnings: tuple[str, ...] = ()
    discovered_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat(timespec="seconds")
    )

    def to_dict(self) -> dict[str, Any]:
        return {
            "app_id": self.app_id,
            "availability": self.availability.value,
            "launch_method": self.launch_method.value if self.launch_method else None,
            "executable_path": self.executable_path,
            "packaged_app_id": self.packaged_app_id,
            "discovery_source": self.discovery_source,
            "expected_process_names": list(self.expected_process_names),
            "verification_status": self.verification_status,
            "warnings": list(self.warnings),
            "discovered_at": self.discovered_at,
        }


@dataclass(frozen=True)
class ProcessRecord:
    """Lightweight process observation from psutil."""

    pid: int
    name: str
    exe_path: str | None = None
    create_time: float | None = None


@dataclass(frozen=True)
class WindowObservation:
    """Read-only Win32 window observation."""

    hwnd: int
    pid: int
    is_visible: bool


@dataclass(frozen=True)
class ApplicationLaunchRequest:
    """Typed request to open an approved application."""

    app_id_or_alias: str
    request_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    session_id: str = ""
    dry_run: bool = False
    launch_policy: ExistingInstancePolicy = ExistingInstancePolicy.REUSE_OR_REPORT_EXISTING
    timeout_seconds: float = 10.0
    input_source: str = "CLI_INTERACTIVE"
    cancellation_token: threading.Event | None = None


@dataclass(frozen=True)
class ApplicationLaunchResult:
    """Structured, JSON-serializable application launch result."""

    request_id: str
    app_id: str | None
    display_name: str
    status: ApplicationLaunchStatus
    launch_method: str | None = None
    launched_pid: int | None = None
    verified_pids: list[int] = field(default_factory=list)
    verified_window_ids: list[int] = field(default_factory=list)
    already_running: bool = False
    dry_run: bool = False
    verification_evidence: list[str] = field(default_factory=list)
    duration_ms: float | None = None
    warnings: list[str] = field(default_factory=list)
    error_code: str | None = None
    message: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "request_id": self.request_id,
            "app_id": self.app_id,
            "display_name": self.display_name,
            "status": self.status.value,
            "launch_method": self.launch_method,
            "launched_pid": self.launched_pid,
            "verified_pids": list(self.verified_pids),
            "verified_window_ids": list(self.verified_window_ids),
            "already_running": self.already_running,
            "dry_run": self.dry_run,
            "verification_evidence": list(self.verification_evidence),
            "duration_ms": self.duration_ms,
            "warnings": list(self.warnings),
            "error_code": self.error_code,
            "message": self.message,
        }
