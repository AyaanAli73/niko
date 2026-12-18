"""Bounded lock-safe PCM audio capture buffer preventing unbounded RAM growth."""

from __future__ import annotations

import threading
from collections import deque

from jarvis_lite.voice.models import AudioFormat


class BoundedAudioBuffer:
    """Thread-safe byte-capped PCM frame buffer safe for audio callbacks."""

    def __init__(self, *, native_format: AudioFormat, max_bytes: int) -> None:
        if max_bytes <= 0:
            raise ValueError("max_bytes must be positive")
        self._format = native_format
        self._max_bytes = max_bytes
        self._chunks: deque[bytearray] = deque()
        self._current_bytes = 0
        self._total_received_bytes = 0
        self._dropped_bytes = 0
        self._overflow_events = 0
        self._stream_overflow_flags = 0
        self._sealed = False
        self._discarded = False
        self._lock = threading.Lock()

    @property
    def max_bytes(self) -> int:
        return self._max_bytes

    @property
    def current_bytes(self) -> int:
        with self._lock:
            return self._current_bytes

    @property
    def total_received_bytes(self) -> int:
        with self._lock:
            return self._total_received_bytes

    @property
    def dropped_bytes(self) -> int:
        with self._lock:
            return self._dropped_bytes

    @property
    def dropped_frames(self) -> int:
        bpf = max(1, self._format.bytes_per_frame)
        with self._lock:
            return self._dropped_bytes // bpf

    @property
    def overflowed(self) -> bool:
        with self._lock:
            return self._overflow_events > 0 or self._stream_overflow_flags > 0

    @property
    def is_sealed(self) -> bool:
        with self._lock:
            return self._sealed

    @property
    def is_discarded(self) -> bool:
        with self._lock:
            return self._discarded

    def write(self, chunk: bytes, *, stream_overflow: bool = False) -> int:
        """Append PCM bytes up to max_bytes capacity; return accepted byte count."""
        with self._lock:
            if self._sealed or self._discarded:
                return 0
            if stream_overflow:
                self._stream_overflow_flags += 1
            if not chunk:
                return 0
            chunk_len = len(chunk)
            self._total_received_bytes += chunk_len
            remaining = self._max_bytes - self._current_bytes
            if remaining <= 0:
                self._dropped_bytes += chunk_len
                self._overflow_events += 1
                return 0
            if chunk_len <= remaining:
                self._chunks.append(bytearray(chunk))
                self._current_bytes += chunk_len
                return chunk_len
            # Truncate cleanly to frame boundary when nearing capacity limit.
            bpf = max(1, self._format.bytes_per_frame)
            accepted = (remaining // bpf) * bpf
            if accepted > 0:
                self._chunks.append(bytearray(chunk[:accepted]))
                self._current_bytes += accepted
            self._dropped_bytes += chunk_len - accepted
            self._overflow_events += 1
            return accepted

    def peek_recent_bytes(self, max_tail_bytes: int = 8192) -> bytes:
        """Non-destructively read recent PCM tail bytes for live level meters."""
        with self._lock:
            if self._discarded or not self._chunks:
                return b""
            collected: list[bytes] = []
            needed = max(0, max_tail_bytes)
            for chunk in reversed(self._chunks):
                if needed <= 0:
                    break
                if len(chunk) <= needed:
                    collected.append(bytes(chunk))
                    needed -= len(chunk)
                else:
                    collected.append(bytes(chunk[-needed:]))
                    needed = 0
            collected.reverse()
            return b"".join(collected)

    def snapshot_stats(self) -> tuple[int, int, bool, int]:
        """Return (current_bytes, dropped_frames, overflowed, stream_overflow_flags)."""
        bpf = max(1, self._format.bytes_per_frame)
        with self._lock:
            return (
                self._current_bytes,
                self._dropped_bytes // bpf,
                self._overflow_events > 0 or self._stream_overflow_flags > 0,
                self._stream_overflow_flags,
            )

    def seal(self) -> bytes:
        """Prevent further writes and return contiguous immutable PCM bytes."""
        with self._lock:
            self._sealed = True
            if self._discarded:
                return b""
            return b"".join(bytes(c) for c in self._chunks)

    def discard(self) -> None:
        """Overwrite mutable buffers with zeroes and release stored audio immediately."""
        with self._lock:
            self._sealed = True
            self._discarded = True
            for chunk in self._chunks:
                chunk[:] = b"\x00" * len(chunk)
            self._chunks.clear()
            self._current_bytes = 0
