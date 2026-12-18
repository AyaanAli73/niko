"""Guarded AgentState finite-state machine & transition table (Phase 09 Part 9.1)."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from enum import Enum
from typing import Any

from jarvis_lite.agent.errors import AgentError


class AgentState(str, Enum):
    IDLE = "IDLE"
    LISTENING = "LISTENING"
    TRANSCRIBING = "TRANSCRIBING"
    PLANNING = "PLANNING"
    CLARIFYING = "CLARIFYING"
    CONFIRMING = "CONFIRMING"
    EXECUTING = "EXECUTING"
    VERIFYING = "VERIFYING"
    SPEAKING = "SPEAKING"
    CANCELLING = "CANCELLING"
    CANCELLED = "CANCELLED"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    SHUTTING_DOWN = "SHUTTING_DOWN"


ACTIVE_AGENT_STATES: frozenset[AgentState] = frozenset(
    {
        AgentState.LISTENING,
        AgentState.TRANSCRIBING,
        AgentState.PLANNING,
        AgentState.CLARIFYING,
        AgentState.CONFIRMING,
        AgentState.EXECUTING,
        AgentState.VERIFYING,
        AgentState.SPEAKING,
        AgentState.CANCELLING,
    }
)

TERMINAL_AGENT_STATES: frozenset[AgentState] = frozenset(
    {
        AgentState.CANCELLED,
        AgentState.COMPLETED,
        AgentState.FAILED,
    }
)

ALLOWED_TRANSITIONS: dict[AgentState, frozenset[AgentState]] = {
    AgentState.IDLE: frozenset({AgentState.LISTENING, AgentState.PLANNING, AgentState.SHUTTING_DOWN}),
    AgentState.LISTENING: frozenset(
        {AgentState.TRANSCRIBING, AgentState.CANCELLING, AgentState.FAILED, AgentState.SHUTTING_DOWN}
    ),
    AgentState.TRANSCRIBING: frozenset(
        {
            AgentState.PLANNING,
            AgentState.CLARIFYING,
            AgentState.CANCELLING,
            AgentState.FAILED,
            AgentState.SHUTTING_DOWN,
        }
    ),
    AgentState.PLANNING: frozenset(
        {
            AgentState.CLARIFYING,
            AgentState.CONFIRMING,
            AgentState.EXECUTING,
            AgentState.SPEAKING,
            AgentState.COMPLETED,
            AgentState.CANCELLING,
            AgentState.FAILED,
            AgentState.SHUTTING_DOWN,
        }
    ),
    AgentState.CLARIFYING: frozenset(
        {
            AgentState.PLANNING,
            AgentState.COMPLETED,
            AgentState.CANCELLING,
            AgentState.CANCELLED,
            AgentState.FAILED,
            AgentState.SHUTTING_DOWN,
        }
    ),
    AgentState.CONFIRMING: frozenset(
        {
            AgentState.EXECUTING,
            AgentState.PLANNING,
            AgentState.CANCELLING,
            AgentState.CANCELLED,
            AgentState.FAILED,
            AgentState.SHUTTING_DOWN,
        }
    ),
    AgentState.EXECUTING: frozenset(
        {AgentState.VERIFYING, AgentState.CANCELLING, AgentState.FAILED, AgentState.SHUTTING_DOWN}
    ),
    AgentState.VERIFYING: frozenset(
        {
            AgentState.EXECUTING,
            AgentState.SPEAKING,
            AgentState.COMPLETED,
            AgentState.CANCELLING,
            AgentState.FAILED,
            AgentState.SHUTTING_DOWN,
        }
    ),
    AgentState.SPEAKING: frozenset(
        {AgentState.COMPLETED, AgentState.CANCELLING, AgentState.FAILED, AgentState.SHUTTING_DOWN}
    ),
    AgentState.CANCELLING: frozenset({AgentState.CANCELLED, AgentState.FAILED, AgentState.SHUTTING_DOWN}),
    AgentState.CANCELLED: frozenset({AgentState.IDLE, AgentState.SHUTTING_DOWN}),
    AgentState.COMPLETED: frozenset({AgentState.IDLE, AgentState.SHUTTING_DOWN}),
    AgentState.FAILED: frozenset({AgentState.IDLE, AgentState.SHUTTING_DOWN}),
    AgentState.SHUTTING_DOWN: frozenset(),
}

PROGRESS_LABELS: dict[AgentState, str] = {
    AgentState.IDLE: "Idle",
    AgentState.LISTENING: "Listening",
    AgentState.TRANSCRIBING: "Recognizing speech",
    AgentState.PLANNING: "Interpreting request",
    AgentState.CLARIFYING: "Waiting for clarification",
    AgentState.CONFIRMING: "Waiting for confirmation",
    AgentState.EXECUTING: "Executing authorized action",
    AgentState.VERIFYING: "Verifying result",
    AgentState.SPEAKING: "Speaking",
    AgentState.CANCELLING: "Cancelling",
    AgentState.CANCELLED: "Cancelled",
    AgentState.COMPLETED: "Completed",
    AgentState.FAILED: "Failed",
    AgentState.SHUTTING_DOWN: "Shutting down",
}


def validate_transition(current: AgentState, target: AgentState) -> None:
    """Enforce guarded state transitions; raise AgentError on illegal moves."""
    if target not in ALLOWED_TRANSITIONS.get(current, frozenset()):
        raise AgentError(
            "ILLEGAL_TRANSITION",
            f"Illegal agent state transition: {current.value} -> {target.value}.",
        )


@dataclass(frozen=True)
class StateTransitionRecord:
    from_state: AgentState
    to_state: AgentState
    event_type: str
    reason: str
    job_id: str
    job_generation: int
    stage_generation: int
    monotonic_timestamp: float

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["from_state"] = self.from_state.value
        d["to_state"] = self.to_state.value
        return d
