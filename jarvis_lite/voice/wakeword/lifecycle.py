"""Validated 13-state Wake-Word lifecycle transition table."""

from __future__ import annotations

from jarvis_lite.voice.wakeword.models import WakewordLifecycleState

WAKE_TRANSITIONS: dict[WakewordLifecycleState, frozenset[WakewordLifecycleState]] = {
    WakewordLifecycleState.DISABLED: frozenset(
        {
            WakewordLifecycleState.INITIALIZING,
            WakewordLifecycleState.RESOURCE_BLOCKED,
            WakewordLifecycleState.FAILED,
        }
    ),
    WakewordLifecycleState.INITIALIZING: frozenset(
        {
            WakewordLifecycleState.ARMED,
            WakewordLifecycleState.RESOURCE_BLOCKED,
            WakewordLifecycleState.FAILED,
            WakewordLifecycleState.DISABLED,
        }
    ),
    WakewordLifecycleState.ARMED: frozenset(
        {
            WakewordLifecycleState.POSSIBLE_WAKE,
            WakewordLifecycleState.WAKE_DETECTED,
            WakewordLifecycleState.SUSPENDED,
            WakewordLifecycleState.RESOURCE_BLOCKED,
            WakewordLifecycleState.DISABLED,
            WakewordLifecycleState.FAILED,
        }
    ),
    WakewordLifecycleState.POSSIBLE_WAKE: frozenset(
        {
            WakewordLifecycleState.ARMED,
            WakewordLifecycleState.WAKE_DETECTED,
            WakewordLifecycleState.SUSPENDED,
            WakewordLifecycleState.DISABLED,
            WakewordLifecycleState.FAILED,
        }
    ),
    WakewordLifecycleState.WAKE_DETECTED: frozenset(
        {
            WakewordLifecycleState.WAITING_FOR_COMMAND,
            WakewordLifecycleState.CAPTURING_COMMAND,
            WakewordLifecycleState.SUSPENDED,
            WakewordLifecycleState.DISABLED,
            WakewordLifecycleState.COOLDOWN,
        }
    ),
    WakewordLifecycleState.WAITING_FOR_COMMAND: frozenset(
        {
            WakewordLifecycleState.CAPTURING_COMMAND,
            WakewordLifecycleState.COOLDOWN,
            WakewordLifecycleState.SUSPENDED,
            WakewordLifecycleState.DISABLED,
            WakewordLifecycleState.FAILED,
        }
    ),
    WakewordLifecycleState.CAPTURING_COMMAND: frozenset(
        {
            WakewordLifecycleState.TRANSCRIBING,
            WakewordLifecycleState.COOLDOWN,
            WakewordLifecycleState.SUSPENDED,
            WakewordLifecycleState.DISABLED,
            WakewordLifecycleState.FAILED,
        }
    ),
    WakewordLifecycleState.TRANSCRIBING: frozenset(
        {
            WakewordLifecycleState.REVIEW_REQUIRED,
            WakewordLifecycleState.COOLDOWN,
            WakewordLifecycleState.SUSPENDED,
            WakewordLifecycleState.DISABLED,
            WakewordLifecycleState.FAILED,
        }
    ),
    WakewordLifecycleState.REVIEW_REQUIRED: frozenset(
        {
            WakewordLifecycleState.COOLDOWN,
            WakewordLifecycleState.ARMED,
            WakewordLifecycleState.SUSPENDED,
            WakewordLifecycleState.DISABLED,
        }
    ),
    WakewordLifecycleState.COOLDOWN: frozenset(
        {
            WakewordLifecycleState.ARMED,
            WakewordLifecycleState.SUSPENDED,
            WakewordLifecycleState.RESOURCE_BLOCKED,
            WakewordLifecycleState.DISABLED,
        }
    ),
    WakewordLifecycleState.SUSPENDED: frozenset(
        {
            WakewordLifecycleState.ARMED,
            WakewordLifecycleState.COOLDOWN,
            WakewordLifecycleState.INITIALIZING,
            WakewordLifecycleState.DISABLED,
            WakewordLifecycleState.RESOURCE_BLOCKED,
        }
    ),
    WakewordLifecycleState.RESOURCE_BLOCKED: frozenset(
        {
            WakewordLifecycleState.DISABLED,
            WakewordLifecycleState.INITIALIZING,
            WakewordLifecycleState.SUSPENDED,
        }
    ),
    WakewordLifecycleState.FAILED: frozenset(
        {
            WakewordLifecycleState.DISABLED,
            WakewordLifecycleState.INITIALIZING,
        }
    ),
}


def validate_wake_transition(
    current: WakewordLifecycleState,
    target: WakewordLifecycleState,
) -> WakewordLifecycleState:
    if current == target:
        return target
    if target not in WAKE_TRANSITIONS.get(current, frozenset()):
        raise RuntimeError(f"Invalid wake-word state transition: {current.value} -> {target.value}")
    return target
