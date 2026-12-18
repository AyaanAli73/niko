"""Model lifecycle state machine, transition guards, and idle unload scheduler."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable

from jarvis_lite.brain.local_model.models import ModelLifecycleState

_ALLOWED_TRANSITIONS: dict[ModelLifecycleState, frozenset[ModelLifecycleState]] = {
    ModelLifecycleState.DISABLED: frozenset({ModelLifecycleState.UNLOADED, ModelLifecycleState.DISABLED}),
    ModelLifecycleState.ASSETS_MISSING: frozenset({ModelLifecycleState.UNLOADED, ModelLifecycleState.ASSETS_INVALID, ModelLifecycleState.DISABLED}),
    ModelLifecycleState.ASSETS_INVALID: frozenset({ModelLifecycleState.UNLOADED, ModelLifecycleState.ASSETS_MISSING, ModelLifecycleState.DISABLED}),
    ModelLifecycleState.UNLOADED: frozenset({
        ModelLifecycleState.LOADING,
        ModelLifecycleState.RESOURCE_BLOCKED,
        ModelLifecycleState.ASSETS_MISSING,
        ModelLifecycleState.ASSETS_INVALID,
        ModelLifecycleState.DISABLED,
        ModelLifecycleState.STOPPED,
    }),
    ModelLifecycleState.RESOURCE_BLOCKED: frozenset({
        ModelLifecycleState.UNLOADED,
        ModelLifecycleState.LOADING,
        ModelLifecycleState.STOPPED,
    }),
    ModelLifecycleState.LOADING: frozenset({
        ModelLifecycleState.READY,
        ModelLifecycleState.CANCELLING,
        ModelLifecycleState.FAILED,
        ModelLifecycleState.UNLOADING,
        ModelLifecycleState.STOPPED,
    }),
    ModelLifecycleState.READY: frozenset({
        ModelLifecycleState.GENERATING,
        ModelLifecycleState.UNLOADING,
        ModelLifecycleState.FAILED,
        ModelLifecycleState.STOPPED,
    }),
    ModelLifecycleState.GENERATING: frozenset({
        ModelLifecycleState.READY,
        ModelLifecycleState.CANCELLING,
        ModelLifecycleState.FAILED,
        ModelLifecycleState.UNLOADING,
    }),
    ModelLifecycleState.CANCELLING: frozenset({
        ModelLifecycleState.UNLOADING,
        ModelLifecycleState.READY,
        ModelLifecycleState.FAILED,
        ModelLifecycleState.STOPPED,
    }),
    ModelLifecycleState.UNLOADING: frozenset({
        ModelLifecycleState.UNLOADED,
        ModelLifecycleState.FAILED,
        ModelLifecycleState.STOPPED,
    }),
    ModelLifecycleState.FAILED: frozenset({
        ModelLifecycleState.UNLOADED,
        ModelLifecycleState.LOADING,
        ModelLifecycleState.UNLOADING,
        ModelLifecycleState.STOPPED,
    }),
    ModelLifecycleState.STOPPED: frozenset({
        ModelLifecycleState.UNLOADED,
        ModelLifecycleState.STOPPED,
    }),
}


class LifecycleCoordinator:
    """Thread-safe lifecycle state machine preventing concurrent spawns and unload races."""

    def __init__(self, initial_state: ModelLifecycleState = ModelLifecycleState.UNLOADED) -> None:
        self._lock = threading.Lock()
        self._state = initial_state
        self._last_activity = time.monotonic()
        self._idle_timer: threading.Timer | None = None

    @property
    def state(self) -> ModelLifecycleState:
        with self._lock:
            return self._state

    @property
    def last_activity_monotonic(self) -> float:
        with self._lock:
            return self._last_activity

    def transition(self, target: ModelLifecycleState) -> ModelLifecycleState:
        with self._lock:
            if target == self._state:
                return self._state
            allowed = _ALLOWED_TRANSITIONS.get(self._state, frozenset())
            if target not in allowed:
                raise RuntimeError(f"Invalid lifecycle transition {self._state.value} -> {target.value}.")
            self._state = target
            self._last_activity = time.monotonic()
            return self._state

    def force_state(self, target: ModelLifecycleState) -> None:
        with self._lock:
            self._state = target
            self._last_activity = time.monotonic()

    def touch_activity(self) -> None:
        with self._lock:
            self._last_activity = time.monotonic()

    def cancel_idle_timer(self) -> None:
        with self._lock:
            if self._idle_timer is not None:
                self._idle_timer.cancel()
                self._idle_timer = None

    def schedule_idle_unload(self, delay_seconds: float, callback: Callable[[], None]) -> None:
        self.cancel_idle_timer()
        if delay_seconds <= 0:
            return

        def _fire() -> None:
            if self.state == ModelLifecycleState.READY:
                callback()

        with self._lock:
            t = threading.Timer(delay_seconds, _fire)
            t.daemon = True
            t.start()
            self._idle_timer = t
