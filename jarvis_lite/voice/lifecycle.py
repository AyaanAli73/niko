"""Validated lifecycle state machine for voice capture sessions."""

from __future__ import annotations

from jarvis_lite.voice.errors import VoiceCaptureError
from jarvis_lite.voice.models import CaptureLifecycleState

CAPTURE_TRANSITIONS: dict[CaptureLifecycleState, frozenset[CaptureLifecycleState]] = {
    CaptureLifecycleState.DISABLED: frozenset(
        {CaptureLifecycleState.IDLE, CaptureLifecycleState.CLOSED}
    ),
    CaptureLifecycleState.IDLE: frozenset(
        {
            CaptureLifecycleState.DISABLED,
            CaptureLifecycleState.STARTING,
            CaptureLifecycleState.CLOSED,
        }
    ),
    CaptureLifecycleState.STARTING: frozenset(
        {
            CaptureLifecycleState.RECORDING,
            CaptureLifecycleState.FAILED,
            CaptureLifecycleState.CANCELLED,
            CaptureLifecycleState.CLOSED,
        }
    ),
    CaptureLifecycleState.RECORDING: frozenset(
        {
            CaptureLifecycleState.STOPPING,
            CaptureLifecycleState.CANCELLED,
            CaptureLifecycleState.FAILED,
            CaptureLifecycleState.CLOSED,
        }
    ),
    CaptureLifecycleState.STOPPING: frozenset(
        {
            CaptureLifecycleState.FINALIZING,
            CaptureLifecycleState.CANCELLED,
            CaptureLifecycleState.FAILED,
            CaptureLifecycleState.CLOSED,
        }
    ),
    CaptureLifecycleState.FINALIZING: frozenset(
        {
            CaptureLifecycleState.READY,
            CaptureLifecycleState.CANCELLED,
            CaptureLifecycleState.FAILED,
            CaptureLifecycleState.DISCARDED,
            CaptureLifecycleState.CLOSED,
        }
    ),
    CaptureLifecycleState.READY: frozenset(
        {
            CaptureLifecycleState.IDLE,
            CaptureLifecycleState.STARTING,
            CaptureLifecycleState.DISCARDED,
            CaptureLifecycleState.CLOSED,
        }
    ),
    CaptureLifecycleState.CANCELLED: frozenset(
        {
            CaptureLifecycleState.IDLE,
            CaptureLifecycleState.STARTING,
            CaptureLifecycleState.DISCARDED,
            CaptureLifecycleState.CLOSED,
        }
    ),
    CaptureLifecycleState.FAILED: frozenset(
        {
            CaptureLifecycleState.IDLE,
            CaptureLifecycleState.STARTING,
            CaptureLifecycleState.DISCARDED,
            CaptureLifecycleState.CLOSED,
        }
    ),
    CaptureLifecycleState.DISCARDED: frozenset(
        {
            CaptureLifecycleState.IDLE,
            CaptureLifecycleState.STARTING,
            CaptureLifecycleState.CLOSED,
        }
    ),
    CaptureLifecycleState.CLOSED: frozenset(),
}


def validate_transition(
    current: CaptureLifecycleState,
    target: CaptureLifecycleState,
) -> CaptureLifecycleState:
    """Enforce valid capture lifecycle transitions."""
    allowed = CAPTURE_TRANSITIONS.get(current, frozenset())
    if target not in allowed:
        raise VoiceCaptureError(
            "CAPTURE_INVALID_STATE",
            f"Invalid capture lifecycle transition: {current.value} -> {target.value}.",
            remediation="Stop or discard the current capture session cleanly before starting a new one.",
        )
    return target
