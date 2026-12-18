"""Coordinated request cancellation helpers for active local model startup and generation."""

from __future__ import annotations

import threading


class InferenceCancellationRegistry:
    """Tracks per-request cancellation events cleanly without polling loops."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._events: dict[str, threading.Event] = {}

    def register(self, request_id: str, external_event: threading.Event | None = None) -> threading.Event:
        ev = external_event or threading.Event()
        with self._lock:
            self._events[request_id] = ev
        return ev

    def cancel(self, request_id: str) -> bool:
        with self._lock:
            ev = self._events.get(request_id)
            if ev is not None:
                ev.set()
                return True
            return False

    def cancel_all(self) -> int:
        with self._lock:
            count = 0
            for ev in self._events.values():
                ev.set()
                count += 1
            return count

    def unregister(self, request_id: str) -> None:
        with self._lock:
            self._events.pop(request_id, None)
