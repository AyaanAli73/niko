"""Typed data contracts for offline microphone discovery, capture, and signal metrics."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any


class CaptureLifecycleState(str, Enum):
    """Explicit state machine for microphone capture sessions."""

    DISABLED = "DISABLED"
    IDLE = "IDLE"
    STARTING = "STARTING"
    RECORDING = "RECORDING"
    STOPPING = "STOPPING"
    FINALIZING = "FINALIZING"
    READY = "READY"
    CANCELLED = "CANCELLED"
    FAILED = "FAILED"
    DISCARDED = "DISCARDED"
    CLOSED = "CLOSED"


@dataclass(frozen=True)
class AudioFormat:
    """Explicit PCM audio format specification."""

    sample_rate: int
    channels: int
    sample_width_bytes: int = 2
    endianness: str = "little"
    dtype: str = "int16"

    @property
    def bytes_per_frame(self) -> int:
        return self.channels * self.sample_width_bytes

    @property
    def bytes_per_second(self) -> int:
        return self.sample_rate * self.bytes_per_frame

    def expected_bytes(self, duration_seconds: float) -> int:
        if duration_seconds <= 0.0:
            return 0
        frames = int(round(duration_seconds * self.sample_rate))
        return frames * self.bytes_per_frame

    def to_dict(self) -> dict[str, Any]:
        return {
            "sample_rate": self.sample_rate,
            "channels": self.channels,
            "sample_width_bytes": self.sample_width_bytes,
            "endianness": self.endianness,
            "dtype": self.dtype,
            "bytes_per_frame": self.bytes_per_frame,
            "bytes_per_second": self.bytes_per_second,
        }


TARGET_CAPTURE_FORMAT = AudioFormat(
    sample_rate=16000,
    channels=1,
    sample_width_bytes=2,
    endianness="little",
    dtype="int16",
)


@dataclass(frozen=True)
class AudioDeviceInfo:
    """Enumerated host audio input endpoint with hardware identity fingerprint."""

    device_index: int
    device_id: str
    name: str
    host_api: str
    max_input_channels: int
    max_output_channels: int
    default_samplerate: int
    is_default_input: bool
    is_selectable: bool = True
    exclusion_reason: str | None = None
    disambiguated_label: str = ""

    def to_safe_dict(self) -> dict[str, Any]:
        return {
            "device_index": self.device_index,
            "device_id": self.device_id,
            "name": self.name,
            "host_api": self.host_api,
            "max_input_channels": self.max_input_channels,
            "max_output_channels": self.max_output_channels,
            "default_samplerate": self.default_samplerate,
            "is_default_input": self.is_default_input,
            "is_selectable": self.is_selectable,
            "exclusion_reason": self.exclusion_reason,
            "disambiguated_label": self.disambiguated_label or f"[{self.host_api}] {self.name}",
        }


@dataclass(frozen=True)
class DeviceSelectionResult:
    """Result of resolving a requested microphone target cleanly without hidden fallback."""

    selected: AudioDeviceInfo | None
    candidates: tuple[AudioDeviceInfo, ...] = ()
    matched_by: str = ""
    error_code: str | None = None
    message: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "selected": self.selected.to_safe_dict() if self.selected is not None else None,
            "candidates": [c.to_safe_dict() for c in self.candidates],
            "matched_by": self.matched_by,
            "error_code": self.error_code,
            "message": self.message,
        }


@dataclass(frozen=True)
class AudioSignalMetrics:
    """Non-NaN finite PCM signal statistics."""

    sample_rate: int
    channels: int
    sample_width_bytes: int
    total_frames: int
    byte_length: int
    duration_seconds: float
    rms_amplitude: float
    peak_amplitude: float
    rms_dbfs: float
    peak_dbfs: float
    clipping_count: int
    clipping_ratio: float
    is_silence: bool
    is_clipped: bool

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class CaptureRequest:
    """Explicit user-triggered microphone capture request."""

    trigger_mode: str = "push_to_talk"  # push_to_talk | manual_command | test_mic
    requested_device: str | None = None
    max_duration_seconds: float | None = None
    min_duration_seconds: float | None = None
    export_wav: bool = False
    cancel_token: Any = None
    auto_endpoint: bool | None = None


@dataclass(frozen=True)
class CaptureSessionInfo:
    """Read-only diagnostic snapshot of an active or completed capture session."""

    session_id: str
    state: CaptureLifecycleState
    trigger_mode: str
    device: AudioDeviceInfo | None
    native_format: AudioFormat | None
    target_format: AudioFormat
    started_at_monotonic: float | None
    stopped_at_monotonic: float | None
    bytes_captured: int
    dropped_bytes: int
    overflowed: bool
    error_code: str | None = None
    error_message: str = ""

    def to_safe_dict(self) -> dict[str, Any]:
        return {
            "session_id": self.session_id,
            "state": self.state.value,
            "trigger_mode": self.trigger_mode,
            "device": self.device.to_safe_dict() if self.device is not None else None,
            "native_format": self.native_format.to_dict()
            if self.native_format is not None
            else None,
            "target_format": self.target_format.to_dict(),
            "started_at_monotonic": self.started_at_monotonic,
            "stopped_at_monotonic": self.stopped_at_monotonic,
            "bytes_captured": self.bytes_captured,
            "dropped_bytes": self.dropped_bytes,
            "overflowed": self.overflowed,
            "error_code": self.error_code,
            "error_message": self.error_message,
        }


@dataclass(frozen=True)
class CaptureResult:
    """Structured final result of a completed, cancelled, or failed capture session."""

    success: bool
    session_id: str
    state: CaptureLifecycleState
    error_code: str | None
    message: str
    remediation: str = ""
    device: AudioDeviceInfo | None = None
    native_format: AudioFormat | None = None
    normalized_format: AudioFormat | None = None
    pcm_bytes: bytes = b""
    metrics: AudioSignalMetrics | None = None
    duration_seconds: float = 0.0
    normalization_applied: bool = False
    overflowed: bool = False
    dropped_frames: int = 0
    cancelled: bool = False
    wav_path: str | None = None
    warnings: list[str] = field(default_factory=list)
    stop_reason: str = "PTT_RELEASED"
    utterance: Any = None

    def to_safe_dict(self) -> dict[str, Any]:
        """Serialize metadata and metrics safely without raw PCM byte payloads."""
        return {
            "success": self.success,
            "session_id": self.session_id,
            "state": self.state.value,
            "error_code": self.error_code,
            "message": self.message,
            "remediation": self.remediation,
            "device": self.device.to_safe_dict() if self.device is not None else None,
            "native_format": self.native_format.to_dict()
            if self.native_format is not None
            else None,
            "normalized_format": self.normalized_format.to_dict()
            if self.normalized_format is not None
            else None,
            "pcm_byte_length": len(self.pcm_bytes),
            "metrics": self.metrics.to_dict() if self.metrics is not None else None,
            "duration_seconds": round(self.duration_seconds, 4),
            "normalization_applied": self.normalization_applied,
            "overflowed": self.overflowed,
            "dropped_frames": self.dropped_frames,
            "cancelled": self.cancelled,
            "wav_path": self.wav_path,
            "stop_reason": self.stop_reason,
            "utterance": self.utterance.to_safe_dict() if self.utterance is not None else None,
            "warnings": list(self.warnings),
        }


@dataclass(frozen=True)
class RecordingIndicatorSnapshot:
    """Lightweight UI/CLI status snapshot for live push-to-talk meter rendering."""

    active: bool
    state: CaptureLifecycleState
    elapsed_seconds: float
    rms_dbfs: float
    peak_dbfs: float
    is_clipping: bool
    overflowed: bool
    dropped_frames: int
    device_name: str
    hotkey_hint: str = "Hold Space or Click Hold-to-Talk"
    vad_state: str = "IDLE"
    noise_floor_dbfs: float | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "active": self.active,
            "state": self.state.value,
            "elapsed_seconds": round(self.elapsed_seconds, 3),
            "rms_dbfs": round(self.rms_dbfs, 2),
            "peak_dbfs": round(self.peak_dbfs, 2),
            "is_clipping": self.is_clipping,
            "overflowed": self.overflowed,
            "dropped_frames": self.dropped_frames,
            "device_name": self.device_name,
            "hotkey_hint": self.hotkey_hint,
            "vad_state": self.vad_state,
            "noise_floor_dbfs": self.noise_floor_dbfs,
        }
