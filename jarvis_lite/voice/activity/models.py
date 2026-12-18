"""Typed contracts for fixed-duration frames, adaptive noise, endpoints, and UtteranceResult."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any

from jarvis_lite.voice.models import TARGET_CAPTURE_FORMAT, AudioFormat


class ActivityClass(str, Enum):
    QUIET = "QUIET"
    ACTIVE_CANDIDATE = "ACTIVE_CANDIDATE"
    UNCERTAIN = "UNCERTAIN"
    INVALID = "INVALID"


class DetectorState(str, Enum):
    IDLE = "IDLE"
    WAITING_FOR_ACTIVITY = "WAITING_FOR_ACTIVITY"
    POSSIBLE_ONSET = "POSSIBLE_ONSET"
    ACTIVE = "ACTIVE"
    POSSIBLE_ENDPOINT = "POSSIBLE_ENDPOINT"
    FINALIZING = "FINALIZING"
    COMPLETED = "COMPLETED"
    NO_ACTIVITY = "NO_ACTIVITY"
    UNCERTAIN = "UNCERTAIN"
    CANCELLED = "CANCELLED"
    FAILED = "FAILED"


class StopReason(str, Enum):
    PTT_RELEASED = "PTT_RELEASED"
    SILENCE_ENDPOINT = "SILENCE_ENDPOINT"
    MAX_DURATION_REACHED = "MAX_DURATION_REACHED"
    INITIAL_ACTIVITY_TIMEOUT = "INITIAL_ACTIVITY_TIMEOUT"
    USER_CANCELLED = "USER_CANCELLED"
    DEVICE_DISCONNECTED = "DEVICE_DISCONNECTED"
    INPUT_OVERFLOW = "INPUT_OVERFLOW"
    BUFFER_LIMIT_REACHED = "BUFFER_LIMIT_REACHED"
    APPLICATION_SHUTDOWN = "APPLICATION_SHUTDOWN"
    CAPTURE_ERROR = "CAPTURE_ERROR"


class AudioQualityFlag(str, Enum):
    NO_ACTIVITY_DETECTED = "NO_ACTIVITY_DETECTED"
    LOW_SIGNAL_LEVEL = "LOW_SIGNAL_LEVEL"
    EXCESSIVE_BACKGROUND_NOISE = "EXCESSIVE_BACKGROUND_NOISE"
    CLIPPING_DETECTED = "CLIPPING_DETECTED"
    INPUT_OVERFLOW = "INPUT_OVERFLOW"
    INCOMPLETE_CAPTURE = "INCOMPLETE_CAPTURE"
    UTTERANCE_TOO_SHORT = "UTTERANCE_TOO_SHORT"
    UTTERANCE_POSSIBLY_TRUNCATED = "UTTERANCE_POSSIBLY_TRUNCATED"
    NOISE_ESTIMATE_UNCERTAIN = "NOISE_ESTIMATE_UNCERTAIN"
    BOUNDARY_ESTIMATE_UNCERTAIN = "BOUNDARY_ESTIMATE_UNCERTAIN"
    DEVICE_CHANGED = "DEVICE_CHANGED"


@dataclass(frozen=True)
class AudioFrame:
    """Single ordered PCM analysis frame anchored by exact sample indices."""

    frame_index: int
    start_sample: int
    end_sample: int
    sample_count: int
    pcm_payload: bytes
    is_partial: bool = False

    def to_safe_dict(self) -> dict[str, Any]:
        return {
            "frame_index": self.frame_index,
            "start_sample": self.start_sample,
            "end_sample": self.end_sample,
            "sample_count": self.sample_count,
            "byte_length": len(self.pcm_payload),
            "is_partial": self.is_partial,
        }


@dataclass(frozen=True)
class FrameFeatures:
    """Frame-level energy and signal measurements without fabricated speech probabilities."""

    frame_index: int
    rms_dbfs: float
    peak_dbfs: float
    clipping_count: int
    zero_crossing_rate: float
    dc_offset_ratio: float
    noise_floor_dbfs: float | None
    activity_margin_db: float | None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class VADDecision:
    """Per-frame activity decision emitted by the endpoint state machine."""

    frame_index: int
    activity_class: ActivityClass
    onset_threshold_dbfs: float
    offset_threshold_dbfs: float
    detector_state: DetectorState
    reason: str

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["activity_class"] = self.activity_class.value
        d["detector_state"] = self.detector_state.value
        return d


@dataclass(frozen=True)
class NoiseEstimate:
    """Bounded statistical ambient noise estimate derived solely from quiet frames."""

    noise_floor_dbfs: float | None
    sample_frame_count: int
    reliable: bool
    device_id: str = ""
    uncertain_reason: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class EffectiveThresholds:
    """Validated hysteresis onset/offset thresholds in dBFS."""

    onset_dbfs: float
    offset_dbfs: float
    adaptive_applied: bool
    noise_floor_dbfs: float | None
    excessive_noise: bool
    uncertain: bool
    reason: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class AudioQualityAssessment:
    """Independent quality and review status for segmented audio."""

    flags: tuple[AudioQualityFlag, ...]
    usable_for_transcription: bool
    review_required: bool
    materially_corrupted: bool
    estimated_snr_db: float | None
    summary: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "flags": [f.value for f in self.flags],
            "usable_for_transcription": self.usable_for_transcription,
            "review_required": self.review_required,
            "materially_corrupted": self.materially_corrupted,
            "estimated_snr_db": self.estimated_snr_db,
            "summary": self.summary,
        }


@dataclass(frozen=True)
class UtteranceResult:
    """Transcription-ready segmented audio metadata paired separately with validated PCM bytes."""

    utterance_id: str
    capture_id: str
    request_id: str
    status: DetectorState
    detector_backend: str
    source_format: AudioFormat
    output_format: AudioFormat
    source_frame_count: int
    output_frame_count: int
    original_duration_ms: float
    retained_duration_ms: float
    activity_duration_ms: float
    speech_start_sample: int | None
    speech_end_sample: int | None
    segment_start_sample: int
    segment_end_sample: int
    noise_floor_dbfs: float | None
    effective_onset_threshold_dbfs: float
    effective_offset_threshold_dbfs: float
    pre_roll_retained_ms: float
    post_roll_retained_ms: float
    stop_reason: StopReason
    quality_flags: tuple[AudioQualityFlag, ...] = ()
    quality_assessment: AudioQualityAssessment | None = None
    complete: bool = False
    usable_for_transcription: bool = False
    review_required: bool = False
    error_code: str | None = None
    message: str = ""
    pcm_bytes: bytes = b""
    warnings: list[str] = field(default_factory=list)

    def to_safe_dict(self) -> dict[str, Any]:
        """Serialize VAD metadata cleanly without exposing raw PCM audio bytes."""
        return {
            "utterance_id": self.utterance_id,
            "capture_id": self.capture_id,
            "request_id": self.request_id,
            "status": self.status.value,
            "detector_backend": self.detector_backend,
            "source_format": self.source_format.to_dict(),
            "output_format": self.output_format.to_dict(),
            "source_frame_count": self.source_frame_count,
            "output_frame_count": self.output_frame_count,
            "original_duration_ms": round(self.original_duration_ms, 2),
            "retained_duration_ms": round(self.retained_duration_ms, 2),
            "activity_duration_ms": round(self.activity_duration_ms, 2),
            "speech_start_sample": self.speech_start_sample,
            "speech_end_sample": self.speech_end_sample,
            "segment_start_sample": self.segment_start_sample,
            "segment_end_sample": self.segment_end_sample,
            "noise_floor_dbfs": self.noise_floor_dbfs,
            "effective_onset_threshold_dbfs": round(self.effective_onset_threshold_dbfs, 2),
            "effective_offset_threshold_dbfs": round(self.effective_offset_threshold_dbfs, 2),
            "pre_roll_retained_ms": round(self.pre_roll_retained_ms, 2),
            "post_roll_retained_ms": round(self.post_roll_retained_ms, 2),
            "stop_reason": self.stop_reason.value,
            "quality_flags": [f.value for f in self.quality_flags],
            "quality_assessment": self.quality_assessment.to_dict() if self.quality_assessment else None,
            "complete": self.complete,
            "usable_for_transcription": self.usable_for_transcription,
            "review_required": self.review_required,
            "error_code": self.error_code,
            "message": self.message,
            "pcm_byte_length": len(self.pcm_bytes),
            "warnings": list(self.warnings),
        }


@dataclass(frozen=True)
class TranscriptResult:
    """Future Part 6.3 offline speech recognition output contract."""

    success: bool
    utterance_id: str
    text: str = ""
    language: str | None = None
    uncertain: bool = True
    error_code: str | None = None
    message: str = "Speech recognition is not implemented in Part 6.2."


class SpeechRecognitionProvider(ABC):
    """Stable Part 6.3 integration boundary consuming only validated UtteranceResult payloads."""

    @abstractmethod
    def is_available(self) -> bool:
        """Return True only when an offline STT runtime & model are ready."""

    @abstractmethod
    def transcribe_utterance(
        self,
        utterance: UtteranceResult,
        *,
        original_pcm: bytes = b"",
    ) -> TranscriptResult:
        """Consume validated segmented audio without direct microphone access."""


DEFAULT_CANONICAL_FORMAT = TARGET_CAPTURE_FORMAT
