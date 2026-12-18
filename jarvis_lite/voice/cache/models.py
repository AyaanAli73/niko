"""Typed contracts for Part 7.4 bounded two-tier static-phrase speech cache."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

from jarvis_lite.voice.synthesis.models import SpeechWaveform


@dataclass(frozen=True)
class CacheEligibilityDecision:
    eligible: bool
    reason: str
    static_phrase_key: str = ""


@dataclass(frozen=True)
class SpeechCacheEntry:
    key_hex: str
    waveform: SpeechWaveform = field(repr=False, compare=False)
    payload_sha256: str
    byte_size: int
    created_monotonic: float
    last_accessed_monotonic: float
    static_phrase_key: str = ""
    in_use_count: int = 0


@dataclass(frozen=True)
class SpeechCacheStats:
    memory_enabled: bool
    disk_enabled: bool
    memory_entries: int
    memory_bytes: int
    memory_max_entries: int
    memory_max_bytes: int
    disk_entries: int
    disk_bytes: int
    disk_max_entries: int
    disk_max_bytes: int
    hits: int
    misses: int
    evictions: int
    corrupt_rejections: int

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
