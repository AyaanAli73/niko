"""Typed scheduling, chunking, lifecycle, and interruption contracts (Part 7.4)."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from enum import Enum, IntEnum
from typing import Any


class SpeechPriority(IntEnum):
    CRITICAL_NOTICE = 0
    CONFIRMATION = 1
    CLARIFICATION = 2
    FINAL_RESULT = 3
    CONVERSATIONAL_REPLY = 4
    ACKNOWLEDGEMENT = 5
    OPTIONAL_PROGRESS = 6


class SpeechLifecycleState(str, Enum):
    IDLE = "IDLE"
    QUEUED = "QUEUED"
    PREPARING = "PREPARING"
    SYNTHESIZING = "SYNTHESIZING"
    READY = "READY"
    PLAYING = "PLAYING"
    STOPPING = "STOPPING"
    CANCELLED = "CANCELLED"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    SHUTTING_DOWN = "SHUTTING_DOWN"


class InterruptionOutcome(str, Enum):
    STOP_REQUESTED = "STOP_REQUESTED"
    PLAYBACK_STOPPED = "PLAYBACK_STOPPED"
    SYNTHESIS_CANCELLED = "SYNTHESIS_CANCELLED"
    CLEANUP_PENDING = "CLEANUP_PENDING"
    CLEANUP_UNVERIFIED = "CLEANUP_UNVERIFIED"
    FAILED = "FAILED"


@dataclass(frozen=True)
class SpeechChunk:
    chunk_id: str
    job_id: str
    sequence_index: int
    source_start: int
    source_end: int
    normalized_text: str
    language: str
    voice_id: str = ""
    preset_id: str = ""
    provider_id: str = "kokoro_onnx"
    expected_audio_format: str = "24000hz_mono_pcm16"
    cache_key: str = ""
    pause_after_ms: int = 100


@dataclass(frozen=True)
class SpeechJob:
    job_id: str
    request_id: str
    response_id: str
    session_id: str
    request_generation: int
    response_kind: str
    language: str
    personality_id: str
    voice_preset_id: str
    provider_preference: str
    speed: float
    priority: SpeechPriority
    created_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat(timespec="seconds")
    )
    expires_at: str | None = None
    configuration_fingerprint: str = ""
    privacy_classification: str = "CLEAR"
    cancellation_reference: Any = None
    chunks: tuple[SpeechChunk, ...] = ()
    allow_cache: bool = True
    play_audio: bool = True


@dataclass(frozen=True)
class SpeechPlaybackResult:
    job_id: str
    status: SpeechLifecycleState
    actual_provider: str = ""
    total_chunks: int = 0
    synthesized_chunks: int = 0
    cache_hits: int = 0
    completed_chunks: int = 0
    partially_played_chunk: int | None = None
    first_audio_ms: float | None = None
    elapsed_ms: float = 0.0
    cancellation_status: str = "NONE"
    cleanup_status: str = "COMPLETE"
    warnings: tuple[str, ...] = ()
    error_code: str | None = None

    def to_safe_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["status"] = self.status.value
        d["warnings"] = list(self.warnings)
        return d
