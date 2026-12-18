"""Active single-recording session holder owning stream handle, timer, and buffer."""

from __future__ import annotations

import threading
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from jarvis_lite.voice.audio_buffer import BoundedAudioBuffer
from jarvis_lite.voice.backend import AudioStreamHandle
from jarvis_lite.voice.lifecycle import validate_transition
from jarvis_lite.voice.models import (
    TARGET_CAPTURE_FORMAT,
    AudioDeviceInfo,
    AudioFormat,
    CaptureLifecycleState,
    CaptureSessionInfo,
)


def is_cancel_triggered(cancel_token: Any) -> bool:
    """Check either threading.Event or CancellationToken-style objects cleanly."""
    if cancel_token is None:
        return False
    if bool(getattr(cancel_token, "is_cancelled", False)):
        return True
    is_set = getattr(cancel_token, "is_set", None)
    if callable(is_set):
        return bool(is_set())
    return False


@dataclass
class ActiveCaptureSession:
    """Encapsulates mutable lifecycle state and resources for one recording session."""

    trigger_mode: str
    device: AudioDeviceInfo
    native_format: AudioFormat
    target_format: AudioFormat
    max_duration_seconds: float
    min_duration_seconds: float
    buffer: BoundedAudioBuffer
    export_wav: bool = False
    cancel_token: Any = None
    clock_fn: Callable[[], float] = time.monotonic
    session_id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    state: CaptureLifecycleState = CaptureLifecycleState.IDLE
    stream: AudioStreamHandle | None = None
    started_at_monotonic: float | None = None
    stopped_at_monotonic: float | None = None
    duration_limit_triggered: bool = False
    auto_endpoint_requested: bool = False
    auto_endpoint_triggered: bool = False
    live_vad: Any = None
    live_mode_warnings: list[str] = field(default_factory=list)
    cancelled: bool = False
    error_code: str | None = None
    error_message: str = ""
    _timer: threading.Timer | None = field(default=None, repr=False)
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def transition(self, target: CaptureLifecycleState) -> None:
        with self._lock:
            self.state = validate_transition(self.state, target)

    def cancel_timer(self) -> None:
        with self._lock:
            if self._timer is not None:
                self._timer.cancel()
                self._timer = None

    def arm_duration_timer(self, callback: Callable[[], None]) -> None:
        self.cancel_timer()
        timer = threading.Timer(self.max_duration_seconds, callback)
        timer.daemon = True
        with self._lock:
            self._timer = timer
        timer.start()

    def close_stream(self) -> None:
        self.cancel_timer()
        if self.live_vad is not None:
            try:
                self.live_vad.close()
            except Exception:  # noqa: BLE001
                pass
            self.live_vad = None
        stream = self.stream
        if stream is not None:
            try:
                stream.stop()
            finally:
                stream.close()

    def to_info(self) -> CaptureSessionInfo:
        cur_bytes, _, overflowed, _ = self.buffer.snapshot_stats()
        return CaptureSessionInfo(
            session_id=self.session_id,
            state=self.state,
            trigger_mode=self.trigger_mode,
            device=self.device,
            native_format=self.native_format,
            target_format=TARGET_CAPTURE_FORMAT,
            started_at_monotonic=self.started_at_monotonic,
            stopped_at_monotonic=self.stopped_at_monotonic,
            bytes_captured=cur_bytes,
            dropped_bytes=self.buffer.dropped_bytes,
            overflowed=overflowed,
            error_code=self.error_code,
            error_message=self.error_message,
        )
