"""Unit tests for model lifecycle state transitions, lazy startup, and idle unload scheduler."""

from __future__ import annotations

import threading
import time

import pytest

from jarvis_lite.brain.local_model.lifecycle import LifecycleCoordinator
from jarvis_lite.brain.local_model.models import ModelLifecycleState


def test_lifecycle_valid_transitions_and_guardrails() -> None:
    lc = LifecycleCoordinator(initial_state=ModelLifecycleState.UNLOADED)
    assert lc.state == ModelLifecycleState.UNLOADED
    lc.transition(ModelLifecycleState.LOADING)
    lc.transition(ModelLifecycleState.READY)
    lc.transition(ModelLifecycleState.GENERATING)
    lc.transition(ModelLifecycleState.READY)
    lc.transition(ModelLifecycleState.UNLOADING)
    lc.transition(ModelLifecycleState.UNLOADED)

    with pytest.raises(RuntimeError):
        lc.transition(ModelLifecycleState.GENERATING)


def test_idle_unload_timer_fires_and_cancels_safely() -> None:
    lc = LifecycleCoordinator(initial_state=ModelLifecycleState.READY)
    fired = threading.Event()

    lc.schedule_idle_unload(0.05, lambda: fired.set())
    assert fired.wait(timeout=1.0)

    # Cancelled before firing when activity resets or timer stops
    fired2 = threading.Event()
    lc.schedule_idle_unload(0.25, lambda: fired2.set())
    lc.cancel_idle_timer()
    time.sleep(0.3)
    assert not fired2.is_set()
