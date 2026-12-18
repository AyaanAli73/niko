"""Audio capture backend abstraction and deterministic synthetic backend for testing."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from jarvis_lite.voice.errors import VoiceCaptureError


@dataclass(frozen=True)
class RawAudioDeviceRecord:
    """Raw device metadata returned by an AudioBackend before filtering."""

    index: int
    name: str
    host_api: str
    max_input_channels: int
    max_output_channels: int
    default_samplerate: float


class AudioStreamHandle(ABC):
    """Handle owning an opened audio capture stream."""

    @abstractmethod
    def start(self) -> None:
        """Start capturing audio blocks into the registered callback."""

    @abstractmethod
    def stop(self) -> None:
        """Stop capturing audio cleanly without discarding buffered data."""

    @abstractmethod
    def close(self) -> None:
        """Release underlying native stream resources."""

    @property
    @abstractmethod
    def is_active(self) -> bool:
        """Whether the underlying stream is currently active."""


class AudioBackend(ABC):
    """Pluggable interface for OS microphone discovery and raw PCM streaming."""

    backend_name: str = "abstract"

    @abstractmethod
    def is_available(self) -> bool:
        """Return True if the backend runtime is importable and ready."""

    @abstractmethod
    def unavailable_reason(self) -> str | None:
        """Return diagnostic message when backend is unavailable."""

    @abstractmethod
    def query_devices(self) -> list[RawAudioDeviceRecord]:
        """List raw audio devices without activating microphone capture."""

    @abstractmethod
    def default_input_index(self) -> int | None:
        """Return the OS default input device index, or None if absent."""

    @abstractmethod
    def check_format_support(
        self,
        device_index: int,
        *,
        channels: int,
        samplerate: int,
        dtype: str = "int16",
    ) -> tuple[bool, str | None]:
        """Check whether a device supports the requested input format."""

    @abstractmethod
    def open_input_stream(
        self,
        *,
        device_index: int,
        samplerate: int,
        channels: int,
        blocksize: int,
        dtype: str,
        callback: Callable[[bytes, int, bool], None],
    ) -> AudioStreamHandle:
        """Open (but do not start) an input stream."""


@dataclass
class FakeAudioStreamHandle(AudioStreamHandle):
    """In-memory deterministic audio stream handle driven by unit/integration tests."""

    backend: FakeAudioBackend
    device_index: int
    samplerate: int
    channels: int
    blocksize: int
    dtype: str
    callback: Callable[[bytes, int, bool], None]
    _active: bool = False
    _closed: bool = False

    def start(self) -> None:
        if self._closed:
            raise VoiceCaptureError(
                "AUDIO_STREAM_START_FAILED", "Cannot start a closed fake stream."
            )
        if self.backend.fail_on_start_error is not None:
            raise self.backend.fail_on_start_error
        self._active = True
        self.backend.start_calls += 1
        # Optional queued chunks for automated synchronous/instant delivery
        for pcm_chunk, overflow in list(self.backend.auto_push_chunks):
            if not self._active:
                break
            frames = len(pcm_chunk) // max(1, self.channels * 2)
            self.callback(pcm_chunk, frames, overflow)

    def stop(self) -> None:
        if self._active:
            self._active = False
            self.backend.stop_calls += 1

    def close(self) -> None:
        self._active = False
        if not self._closed:
            self._closed = True
            self.backend.close_calls += 1

    @property
    def is_active(self) -> bool:
        return self._active

    def inject_pcm(self, pcm_bytes: bytes, *, overflow: bool = False) -> None:
        """Push synthetic PCM frames into the active stream callback."""
        if not self._active or self._closed:
            return
        frames = len(pcm_bytes) // max(1, self.channels * 2)
        self.callback(pcm_bytes, frames, overflow)


def default_synthetic_devices() -> list[RawAudioDeviceRecord]:
    """Realistic deterministic device table used when testing without host hardware."""
    return [
        RawAudioDeviceRecord(
            index=0,
            name="Default Synthetic Microphone",
            host_api="Windows WASAPI",
            max_input_channels=1,
            max_output_channels=0,
            default_samplerate=16000.0,
        ),
        RawAudioDeviceRecord(
            index=1,
            name="Speakers (Realtek High Definition Audio)",
            host_api="Windows WASAPI",
            max_input_channels=0,
            max_output_channels=2,
            default_samplerate=48000.0,
        ),
        RawAudioDeviceRecord(
            index=2,
            name="Stereo Mix (Realtek(R) Audio)",
            host_api="Windows WDM-KS",
            max_input_channels=2,
            max_output_channels=0,
            default_samplerate=48000.0,
        ),
    ]


@dataclass
class FakeAudioBackend(AudioBackend):
    """Controlled test/synthetic audio backend (never selected as a production fallback)."""

    devices: list[RawAudioDeviceRecord] = field(default_factory=default_synthetic_devices)
    default_input: int | None = 0
    available: bool = True
    unavailable_msg: str | None = None
    supported_formats: dict[int, set[tuple[int, int]]] | None = None
    unsupported_reason: str = "Requested samplerate or channel count is not supported."
    fail_on_query_error: Exception | None = None
    fail_on_open_error: Exception | None = None
    fail_on_start_error: Exception | None = None
    auto_push_chunks: list[tuple[bytes, bool]] = field(default_factory=list)
    start_calls: int = 0
    stop_calls: int = 0
    close_calls: int = 0
    opened_streams: list[FakeAudioStreamHandle] = field(default_factory=list)
    query_calls: int = 0

    backend_name: str = "fake_test"

    def is_available(self) -> bool:
        return self.available

    def unavailable_reason(self) -> str | None:
        return self.unavailable_msg

    def query_devices(self) -> list[RawAudioDeviceRecord]:
        self.query_calls += 1
        if self.fail_on_query_error is not None:
            raise self.fail_on_query_error
        return list(self.devices)

    def default_input_index(self) -> int | None:
        return self.default_input

    def check_format_support(
        self,
        device_index: int,
        *,
        channels: int,
        samplerate: int,
        dtype: str = "int16",
    ) -> tuple[bool, str | None]:
        if dtype != "int16":
            return False, f"Unsupported dtype '{dtype}'."
        dev = next((d for d in self.devices if d.index == device_index), None)
        if dev is None or dev.max_input_channels < channels or channels < 1:
            return False, "Device lacks requested input channels."
        if self.supported_formats is not None and device_index in self.supported_formats:
            if (int(samplerate), int(channels)) not in self.supported_formats[device_index]:
                return False, self.unsupported_reason
        return True, None

    def open_input_stream(
        self,
        *,
        device_index: int,
        samplerate: int,
        channels: int,
        blocksize: int,
        dtype: str,
        callback: Callable[[bytes, int, bool], None],
    ) -> FakeAudioStreamHandle:
        if self.fail_on_open_error is not None:
            raise self.fail_on_open_error
        ok, err = self.check_format_support(
            device_index, channels=channels, samplerate=samplerate, dtype=dtype
        )
        if not ok:
            raise VoiceCaptureError("AUDIO_FORMAT_UNSUPPORTED", err or "Format unsupported.")
        handle = FakeAudioStreamHandle(
            backend=self,
            device_index=device_index,
            samplerate=samplerate,
            channels=channels,
            blocksize=blocksize,
            dtype=dtype,
            callback=callback,
        )
        self.opened_streams.append(handle)
        return handle

    @property
    def last_stream(self) -> FakeAudioStreamHandle | None:
        return self.opened_streams[-1] if self.opened_streams else None

    def get_extra_info(self) -> dict[str, Any]:
        return {
            "backend": self.backend_name,
            "query_calls": self.query_calls,
            "start_calls": self.start_calls,
            "stop_calls": self.stop_calls,
            "close_calls": self.close_calls,
        }
