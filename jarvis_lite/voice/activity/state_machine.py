"""Validated state machine for utterance onset, pauses, endpointing, and cancellation."""

from __future__ import annotations

from jarvis_lite.voice.activity.errors import VadError
from jarvis_lite.voice.activity.models import DetectorState

UTT_TRANSITIONS: dict[DetectorState, frozenset[DetectorState]] = {
    DetectorState.IDLE: frozenset(
        {DetectorState.WAITING_FOR_ACTIVITY, DetectorState.CANCELLED, DetectorState.FAILED}
    ),
    DetectorState.WAITING_FOR_ACTIVITY: frozenset(
        {
            DetectorState.POSSIBLE_ONSET,
            DetectorState.FINALIZING,
            DetectorState.NO_ACTIVITY,
            DetectorState.UNCERTAIN,
            DetectorState.CANCELLED,
            DetectorState.FAILED,
        }
    ),
    DetectorState.POSSIBLE_ONSET: frozenset(
        {
            DetectorState.WAITING_FOR_ACTIVITY,
            DetectorState.ACTIVE,
            DetectorState.FINALIZING,
            DetectorState.NO_ACTIVITY,
            DetectorState.UNCERTAIN,
            DetectorState.CANCELLED,
            DetectorState.FAILED,
        }
    ),
    DetectorState.ACTIVE: frozenset(
        {
            DetectorState.POSSIBLE_ENDPOINT,
            DetectorState.FINALIZING,
            DetectorState.UNCERTAIN,
            DetectorState.CANCELLED,
            DetectorState.FAILED,
        }
    ),
    DetectorState.POSSIBLE_ENDPOINT: frozenset(
        {
            DetectorState.ACTIVE,
            DetectorState.FINALIZING,
            DetectorState.COMPLETED,
            DetectorState.UNCERTAIN,
            DetectorState.CANCELLED,
            DetectorState.FAILED,
        }
    ),
    DetectorState.FINALIZING: frozenset(
        {
            DetectorState.COMPLETED,
            DetectorState.NO_ACTIVITY,
            DetectorState.UNCERTAIN,
            DetectorState.CANCELLED,
            DetectorState.FAILED,
        }
    ),
    DetectorState.COMPLETED: frozenset({DetectorState.IDLE}),
    DetectorState.NO_ACTIVITY: frozenset({DetectorState.IDLE}),
    DetectorState.UNCERTAIN: frozenset({DetectorState.IDLE}),
    DetectorState.CANCELLED: frozenset({DetectorState.IDLE}),
    DetectorState.FAILED: frozenset({DetectorState.IDLE}),
}


def transition_detector_state(current: DetectorState, target: DetectorState) -> DetectorState:
    """Validate utterance detector transitions cleanly."""
    if current == target:
        return target
    allowed = UTT_TRANSITIONS.get(current, frozenset())
    if target not in allowed:
        raise VadError(
            "VAD_PROCESSING_FAILED",
            f"Invalid VAD detector state transition: {current.value} -> {target.value}.",
        )
    return target
