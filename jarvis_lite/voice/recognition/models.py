"""Typed contracts for Whisper assets, transcription requests, segments, and TranscriptResult."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any

from jarvis_lite.voice.models import TARGET_CAPTURE_FORMAT, AudioFormat


class SttLifecycleState(str, Enum):
    DISABLED = "DISABLED"
    ASSETS_MISSING = "ASSETS_MISSING"
    READY = "READY"
    VALIDATING_AUDIO = "VALIDATING_AUDIO"
    WAITING_FOR_RESOURCES = "WAITING_FOR_RESOURCES"
    STARTING = "STARTING"
    TRANSCRIBING = "TRANSCRIBING"
    FINALIZING = "FINALIZING"
    COMPLETED = "COMPLETED"
    CANCELLED = "CANCELLED"
    FAILED = "FAILED"


class TranscriptStatus(str, Enum):
    TRANSCRIBED = "TRANSCRIBED"
    TRANSCRIBED_REVIEW_REQUIRED = "TRANSCRIBED_REVIEW_REQUIRED"
    NO_SPEECH = "NO_SPEECH"
    EMPTY_TRANSCRIPT = "EMPTY_TRANSCRIPT"
    AUDIO_REJECTED = "AUDIO_REJECTED"
    RESOURCE_BLOCKED = "RESOURCE_BLOCKED"
    CANCELLED = "CANCELLED"
    FAILED = "FAILED"


@dataclass(frozen=True)
class WhisperModelSpec:
    model_id: str
    display_name: str
    model_family: str
    multilingual: bool
    quantization: str
    source_repository: str
    repository_url: str
    source_revision: str
    filename: str
    relative_path: str
    download_url: str
    expected_size_bytes: int
    expected_sha256: str
    license: str
    license_url: str
    license_path: str


@dataclass(frozen=True)
class WhisperRuntimeSpec:
    runtime_id: str
    runtime_release: str
    runtime_release_url: str
    runtime_archive_name: str
    runtime_download_url: str
    runtime_archive_size_bytes: int
    runtime_archive_sha256: str
    runtime_directory: str
    executable_name: str
    runtime_license: str
    estimated_ram_mb: int
    estimated_extracted_runtime_mb: int
    free_disk_reserve_mb: int


@dataclass(frozen=True)
class SpeechModelManifest:
    schema_version: int
    default_model_id: str
    models: dict[str, WhisperModelSpec]
    runtime: WhisperRuntimeSpec


@dataclass(frozen=True)
class SttLocalReceipt:
    schema_version: int
    model_id: str
    model_path: str
    model_size_bytes: int
    model_sha256: str
    runtime_release: str
    runtime_archive_digest: str
    executable_path: str
    executable_digest: str
    required_runtime_files: dict[str, str]
    verified_at: str
    source_type: str  # authorized_download | offline_import

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class SttAssetPrepPlan:
    model_id: str
    model_already_verified: bool
    runtime_already_verified: bool
    license_present: bool
    missing_assets: tuple[str, ...]
    expected_download_bytes: int
    expected_installed_bytes: int
    peak_temp_bytes: int
    free_disk_bytes: int
    free_disk_reserve_bytes: int
    storage_sufficient: bool
    cpu_compatible: bool
    cpu_features: tuple[str, ...]
    reasons: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["missing_assets"] = list(self.missing_assets)
        d["cpu_features"] = list(self.cpu_features)
        d["reasons"] = list(self.reasons)
        return d


@dataclass(frozen=True)
class SttAssetVerificationReport:
    verified: bool
    model_verified: bool
    runtime_verified: bool
    model_path: str | None
    executable_path: str | None
    error_code: str | None
    message: str
    missing_files: tuple[str, ...] = ()
    dll_count: int = 0
    receipt_present: bool = False

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["missing_files"] = list(self.missing_files)
        return d


@dataclass(frozen=True)
class TranscriptSegment:
    segment_index: int
    start_ms: int
    end_ms: int
    capture_offset_start_ms: int
    capture_offset_end_ms: int
    text: str
    no_speech_prob: float | None = None
    avg_logprob: float | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class RecognitionMetrics:
    model_load_ms: float | None = None
    inference_ms: float | None = None
    cleanup_ms: float | None = None
    peak_worker_rss_mb: float | None = None
    process_cpu_percent: float | None = None
    temp_wav_bytes: int = 0
    native_json_bytes: int = 0
    confidence_available: bool = False
    mean_no_speech_prob: float | None = None
    mean_logprob: float | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class RecognitionRequest:
    pcm_bytes: bytes
    audio_format: AudioFormat = TARGET_CAPTURE_FORMAT
    capture_id: str = ""
    utterance_id: str = ""
    request_id: str = ""
    requested_language: str = "auto"
    utterance_segment_start_ms: int = 0
    vad_quality_flags: tuple[str, ...] = ()
    vad_uncertain: bool = False
    vad_no_speech: bool = False
    preview_only: bool = True
    allow_temporary_wav: bool | None = None
    cancel_token: Any = None
    timeout_seconds: float | None = None


@dataclass(frozen=True)
class TranscriptResult:
    transcript_id: str
    request_id: str
    capture_id: str
    utterance_id: str
    provider_id: str
    model_id: str
    runtime_version: str
    status: TranscriptStatus
    requested_language: str
    detected_language: str | None = None
    raw_text: str = ""
    segments: tuple[TranscriptSegment, ...] = ()
    recognition_metrics: RecognitionMetrics = field(default_factory=RecognitionMetrics)
    quality_flags: tuple[str, ...] = ()
    review_required: bool = True
    transcription_duration_ms: float = 0.0
    audio_duration_ms: float = 0.0
    realtime_factor: float | None = None
    complete: bool = False
    warnings: list[str] = field(default_factory=list)
    error_code: str | None = None
    message: str = ""
    cleanup_status: str = "not_applicable"
    temp_files_remaining: tuple[str, ...] = ()
    preview_only: bool = True

    def to_safe_dict(self, *, include_transcript_text: bool = False) -> dict[str, Any]:
        """Serialize metadata safely; redact raw spoken text unless explicitly requested for UI review."""
        return {
            "transcript_id": self.transcript_id,
            "request_id": self.request_id,
            "capture_id": self.capture_id,
            "utterance_id": self.utterance_id,
            "provider_id": self.provider_id,
            "model_id": self.model_id,
            "runtime_version": self.runtime_version,
            "status": self.status.value,
            "requested_language": self.requested_language,
            "detected_language": self.detected_language,
            "raw_text": self.raw_text if include_transcript_text else f"<redacted:{len(self.raw_text)} chars>",
            "raw_text_length": len(self.raw_text),
            "segment_count": len(self.segments),
            "segments": [s.to_dict() for s in self.segments] if include_transcript_text else [],
            "recognition_metrics": self.recognition_metrics.to_dict(),
            "quality_flags": list(self.quality_flags),
            "review_required": self.review_required,
            "transcription_duration_ms": round(self.transcription_duration_ms, 2),
            "audio_duration_ms": round(self.audio_duration_ms, 2),
            "realtime_factor": round(self.realtime_factor, 4) if self.realtime_factor is not None else None,
            "complete": self.complete,
            "warnings": list(self.warnings),
            "error_code": self.error_code,
            "message": self.message,
            "cleanup_status": self.cleanup_status,
            "temp_files_remaining": list(self.temp_files_remaining),
            "preview_only": self.preview_only,
        }
