"""WakeWordProvider abstraction, DisabledWakeProvider, FakeWakeWordProvider, and 80ms frame assembler."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, Iterable

WAKE_FRAME_SAMPLES = 1280  # 80 ms @ 16 kHz
WAKE_FRAME_BYTES = 2560  # 1280 * 2 bytes (int16 mono)


class WakeFrameAssembler:
    """Assembles arbitrary PCM16 mono chunks into exact 80ms (2560-byte) frames without dropping samples."""

    def __init__(self, frame_bytes: int = WAKE_FRAME_BYTES) -> None:
        self._frame_bytes = max(320, int(frame_bytes))
        self._buf = bytearray()

    def push(self, pcm_bytes: bytes) -> list[bytes]:
        if not pcm_bytes:
            return []
        self._buf.extend(pcm_bytes)
        frames: list[bytes] = []
        while len(self._buf) >= self._frame_bytes:
            frames.append(bytes(self._buf[: self._frame_bytes]))
            del self._buf[: self._frame_bytes]
        return frames

    def reset(self) -> None:
        self._buf.clear()


class BaseWakeWordProvider(ABC):
    """Unified offline wake-word engine interface."""

    provider_id: str = "unknown"
    phrase_id: str = "hey_jarvis"

    @abstractmethod
    def is_available(self) -> bool:
        """Return True when runtime dependency and verified local models are ready."""

    @abstractmethod
    def initialize(self) -> bool:
        """Load local wake-word inference resources without hitting network endpoints."""

    @abstractmethod
    def process_audio_frame(self, frame_pcm: bytes) -> float:
        """Score one 80ms (2560-byte) 16kHz/mono/int16 frame and return [0.0..1.0]."""

    @abstractmethod
    def reset(self) -> None:
        """Reset temporal feature/smoothing state between sessions or after playback."""

    @abstractmethod
    def get_status(self) -> dict[str, Any]:
        """Return non-sensitive readiness & runtime metadata."""

    @abstractmethod
    def shutdown(self) -> None:
        """Release detector sessions cleanly."""


class DisabledWakeProvider(BaseWakeWordProvider):
    provider_id = "disabled"

    def is_available(self) -> bool:
        return False

    def initialize(self) -> bool:
        return False

    def process_audio_frame(self, frame_pcm: bytes) -> float:
        return 0.0

    def reset(self) -> None:
        return None

    def get_status(self) -> dict[str, Any]:
        return {"provider_id": self.provider_id, "available": False, "initialized": False}

    def shutdown(self) -> None:
        return None


class FakeWakeWordProvider(BaseWakeWordProvider):
    """Deterministic test/evaluation double supporting scripted score sequences (no microphone or GPU)."""

    provider_id = "fake_openwakeword"

    def __init__(
        self,
        *,
        scores: Iterable[float] = (),
        default_score: float = 0.0,
        available: bool = True,
    ) -> None:
        self._script = list(float(s) for s in scores)
        self._default_score = float(default_score)
        self._available = available
        self._initialized = False
        self._cursor = 0
        self.frames_processed = 0

    def set_scores(self, scores: Iterable[float]) -> None:
        self._script = [float(s) for s in scores]
        self._cursor = 0

    def is_available(self) -> bool:
        return self._available

    def initialize(self) -> bool:
        if not self._available:
            return False
        self._initialized = True
        return True

    def process_audio_frame(self, frame_pcm: bytes) -> float:
        if not self._initialized:
            return 0.0
        if len(frame_pcm) != WAKE_FRAME_BYTES:
            raise ValueError(f"Expected {WAKE_FRAME_BYTES} PCM bytes (80ms @ 16kHz), got {len(frame_pcm)}.")
        self.frames_processed += 1
        if self._cursor < len(self._script):
            val = self._script[self._cursor]
            self._cursor += 1
            return max(0.0, min(1.0, val))
        return max(0.0, min(1.0, self._default_score))

    def reset(self) -> None:
        self._cursor = 0

    def get_status(self) -> dict[str, Any]:
        return {
            "provider_id": self.provider_id,
            "phrase_id": self.phrase_id,
            "available": self._available,
            "initialized": self._initialized,
            "frames_processed": self.frames_processed,
        }

    def shutdown(self) -> None:
        self._initialized = False
