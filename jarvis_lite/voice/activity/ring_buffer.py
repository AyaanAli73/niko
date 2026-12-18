"""Bounded session-only pre-roll ring buffer for PCM frames."""

from __future__ import annotations

from collections import deque

from jarvis_lite.voice.activity.models import AudioFrame


class PreRollRingBuffer:
    """Fixed-capacity FIFO holding pre-onset frames only while capture is active."""

    def __init__(self, *, max_frames: int) -> None:
        self._max_frames = max(0, int(max_frames))
        self._frames: deque[AudioFrame] = deque(maxlen=self._max_frames if self._max_frames > 0 else 1)

    @property
    def max_frames(self) -> int:
        return self._max_frames

    def __len__(self) -> int:
        if self._max_frames == 0:
            return 0
        return len(self._frames)

    def push(self, frame: AudioFrame) -> None:
        if self._max_frames == 0:
            return
        self._frames.append(frame)

    def snapshot_frames(self) -> list[AudioFrame]:
        if self._max_frames == 0:
            return []
        return list(self._frames)

    def earliest_sample(self) -> int | None:
        if self._max_frames == 0 or not self._frames:
            return None
        return self._frames[0].start_sample

    def clear(self) -> None:
        self._frames.clear()
