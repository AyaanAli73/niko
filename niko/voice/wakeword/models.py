"""Typed contracts and lifecycle states for Part 6.5 optional Hey Jarvis wake-word engine."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any


class WakewordLifecycleState(str, Enum):
    DISABLED = "DISABLED"
    INITIALIZING = "INITIALIZING"
    ARMED = "ARMED"
    POSSIBLE_WAKE = "POSSIBLE_WAKE"
    WAKE_DETECTED = "WAKE_DETECTED"
    WAITING_FOR_COMMAND = "WAITING_FOR_COMMAND"
    CAPTURING_COMMAND = "CAPTURING_COMMAND"
    TRANSCRIBING = "TRANSCRIBING"
    REVIEW_REQUIRED = "REVIEW_REQUIRED"
    COOLDOWN = "COOLDOWN"
    SUSPENDED = "SUSPENDED"
    RESOURCE_BLOCKED = "RESOURCE_BLOCKED"
    FAILED = "FAILED"


@dataclass(frozen=True)
class WakeFramePrediction:
    wake_phrase_id: str
    observed_score: float
    frame_index: int
    observed_at_monotonic: float
    detection_status: str  # BELOW_THRESHOLD | POSSIBLE | DETECTED | COOLDOWN_SUPPRESSED
    consecutive_hits: int
    speaker_identity_verified: bool = False  # Wake word never acts as speaker auth

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class WakeAssetPrepPlan:
    provider: str
    target_phrase: str
    total_download_bytes_estimate: int
    total_extracted_bytes_estimate: int
    free_disk_bytes: int
    required_free_bytes: int
    enough_disk_space: bool
    dependencies_installed: bool
    dependency_note: str
    code_license: str
    pretrained_model_license: str
    non_commercial_notice: str
    missing_files: tuple[str, ...] = ()
    requires_manual_digest_approval: bool = True

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["missing_files"] = list(self.missing_files)
        return d


@dataclass(frozen=True)
class WakeAssetVerificationReport:
    verified: bool
    provider: str
    target_phrase: str
    assets_present: bool
    receipt_present: bool
    code_license: str
    pretrained_model_license: str
    file_hashes: dict[str, str] = field(default_factory=dict)
    missing_files: tuple[str, ...] = ()
    issues: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["missing_files"] = list(self.missing_files)
        return d


@dataclass(frozen=True)
class WakeCaptureOutcome:
    accepted: bool
    state: WakewordLifecycleState
    request_generation: int
    wake_prediction: WakeFramePrediction | None = None
    timed_out_no_command: bool = False
    cancelled: bool = False
    command_pcm_bytes: bytes = b""
    error_code: str | None = None
    message: str = ""

    def to_safe_dict(self) -> dict[str, Any]:
        return {
            "accepted": self.accepted,
            "state": self.state.value,
            "request_generation": self.request_generation,
            "wake_prediction": self.wake_prediction.to_dict() if self.wake_prediction else None,
            "timed_out_no_command": self.timed_out_no_command,
            "cancelled": self.cancelled,
            "command_audio_bytes": len(self.command_pcm_bytes),
            "error_code": self.error_code,
            "message": self.message,
        }
