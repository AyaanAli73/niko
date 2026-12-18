"""Typed contracts for Part 7.1 SpeechRequest, SpeechWaveform, SpeechResult, and provider states."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any


class TtsProviderState(str, Enum):
    DISABLED = "DISABLED"
    DEPENDENCY_MISSING = "DEPENDENCY_MISSING"
    ASSETS_MISSING = "ASSETS_MISSING"
    INCOMPATIBLE = "INCOMPATIBLE"
    AVAILABLE = "AVAILABLE"
    OPERATIONALLY_VERIFIED = "OPERATIONALLY_VERIFIED"
    RESOURCE_BLOCKED = "RESOURCE_BLOCKED"
    FAILED = "FAILED"


class TtsSynthesisStatus(str, Enum):
    DISABLED = "DISABLED"
    ASSETS_MISSING = "ASSETS_MISSING"
    INCOMPATIBLE = "INCOMPATIBLE"
    RESOURCE_BLOCKED = "RESOURCE_BLOCKED"
    SYNTHESIZING = "SYNTHESIZING"
    SYNTHESIZED = "SYNTHESIZED"
    PLAYING = "PLAYING"
    PLAYBACK_COMPLETED = "PLAYBACK_COMPLETED"
    CANCELLED = "CANCELLED"
    FAILED = "FAILED"
    CLEANUP_UNVERIFIED = "CLEANUP_UNVERIFIED"


@dataclass(frozen=True)
class SpeechRequest:
    request_id: str
    text: str
    requested_language: str = "en"
    voice_id: str = ""
    preset_id: str = ""
    speed: float = 1.0
    deadline_monotonic: float | None = None
    cancellation_reference: Any = None
    playback_requested: bool = False
    explicit_wav_export_path: str | None = None
    strategy_override: str = ""
    response_metadata: Any = None
    skip_normalization: bool = False


@dataclass(frozen=True)
class SpeechWaveform:
    """In-memory validated audio waveform container (excluded from default JSON diagnostics)."""

    sample_rate: int
    channels: int
    frame_count: int
    duration_ms: float
    peak_abs: float
    clipped_samples: int
    pcm16_bytes: bytes

    def to_metadata_dict(self) -> dict[str, Any]:
        return {
            "sample_rate": self.sample_rate,
            "channels": self.channels,
            "frame_count": self.frame_count,
            "duration_ms": round(self.duration_ms, 2),
            "peak_abs": round(self.peak_abs, 4),
            "clipped_samples": self.clipped_samples,
            "pcm16_byte_length": len(self.pcm16_bytes),
        }


@dataclass(frozen=True)
class SpeechResult:
    request_id: str
    provider_id: str
    model_id: str
    voice_id: str
    language: str
    status: TtsSynthesisStatus
    sample_rate: int = 0
    channels: int = 1
    audio_frame_count: int = 0
    audio_duration_ms: float = 0.0
    synthesis_duration_ms: float = 0.0
    playback_duration_ms: float = 0.0
    playback_status: str = "not_requested"
    phonemizer_used: str = ""
    phoneme_token_count: int = 0
    warnings: tuple[str, ...] = ()
    error_code: str | None = None
    message: str = ""
    fallback_used: bool = False
    normalized_applied: bool = False
    normalization_strategy: str = ""
    segment_count: int = 1
    waveform: SpeechWaveform | None = field(default=None, repr=False, compare=False)

    def to_safe_dict(self) -> dict[str, Any]:
        """Serialize diagnostic/result metadata strictly without raw spoken text or binary audio."""
        d = asdict(self)
        d.pop("waveform", None)
        d["status"] = self.status.value
        d["warnings"] = list(self.warnings)
        return d


@dataclass(frozen=True)
class TtsProviderDescriptor:
    provider_id: str
    display_name: str
    implemented: bool
    enabled: bool
    state: TtsProviderState
    supported_languages: tuple[str, ...]
    dependencies_satisfied: bool
    dependency_note: str
    assets_present: bool
    asset_verified: bool
    operational_verified: bool
    estimated_ram_mb: float
    license: str
    limitations: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["state"] = self.state.value
        d["supported_languages"] = list(self.supported_languages)
        d["limitations"] = list(self.limitations)
        return d
