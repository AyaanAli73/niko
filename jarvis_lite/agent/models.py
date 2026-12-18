"""Typed AgentJob, AgentEvent, AgentJobResult, and SubsystemStates contracts."""

from __future__ import annotations

import threading
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any

from jarvis_lite.agent.state import AgentState, StateTransitionRecord


class AgentEventType(str, Enum):
    REQUEST_ADMITTED = "REQUEST_ADMITTED"
    CAPTURE_STARTED = "CAPTURE_STARTED"
    CAPTURE_COMPLETED = "CAPTURE_COMPLETED"
    TRANSCRIPT_READY = "TRANSCRIPT_READY"
    TRANSCRIPT_REVIEW_REQUIRED = "TRANSCRIPT_REVIEW_REQUIRED"
    PLAN_READY = "PLAN_READY"
    CLARIFICATION_REQUIRED = "CLARIFICATION_REQUIRED"
    CLARIFICATION_RECEIVED = "CLARIFICATION_RECEIVED"
    CONFIRMATION_REQUIRED = "CONFIRMATION_REQUIRED"
    CONFIRMATION_RECEIVED = "CONFIRMATION_RECEIVED"
    EXECUTION_STARTED = "EXECUTION_STARTED"
    EXECUTION_FINISHED = "EXECUTION_FINISHED"
    VERIFICATION_FINISHED = "VERIFICATION_FINISHED"
    RESPONSE_READY = "RESPONSE_READY"
    SPEECH_FINISHED = "SPEECH_FINISHED"
    CANCEL_REQUESTED = "CANCEL_REQUESTED"
    CLEANUP_FINISHED = "CLEANUP_FINISHED"
    EMERGENCY_STOP_REQUESTED = "EMERGENCY_STOP_REQUESTED"
    SHUTDOWN_REQUESTED = "SHUTDOWN_REQUESTED"
    FINALIZED = "FINALIZED"


@dataclass(frozen=True)
class AgentEvent:
    event_id: str
    event_type: AgentEventType
    job_id: str
    session_id: str
    job_generation: int
    stage_generation: int
    producer_id: str
    monotonic_timestamp: float = field(default_factory=time.monotonic)
    bounded_payload: dict[str, Any] = field(default_factory=dict)
    trusted_source: bool = True


@dataclass
class AgentJob:
    job_id: str
    request_id: str
    session_id: str
    generation: int
    input_source: str
    original_request: str
    normalized_request: str
    configuration_fingerprint: str
    deadline_monotonic: float
    execution_deadline_monotonic: float
    stage_generation: int = 1
    active_state: AgentState = AgentState.PLANNING
    created_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat(timespec="seconds")
    )
    admitted_at_monotonic: float = field(default_factory=time.monotonic)
    cancel_event: threading.Event = field(default_factory=threading.Event, repr=False)
    selected_action: dict[str, Any] | None = None
    pending_clarification: dict[str, Any] | None = None
    pending_confirmation: dict[str, Any] | None = None
    execution_receipt: dict[str, Any] | None = None
    verification_result: dict[str, Any] | None = None
    response_reference: str = ""
    transitions: list[StateTransitionRecord] = field(default_factory=list)


@dataclass(frozen=True)
class AgentJobResult:
    job_id: str
    request_id: str
    session_id: str
    terminal_state: AgentState
    action_outcome: str
    verification_status: str
    side_effect_possible: bool
    speech_delivery_status: str
    cancellation_status: str
    cleanup_status: str
    elapsed_ms: float
    error_code: str | None = None
    safe_message: str = ""

    def to_safe_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["terminal_state"] = self.terminal_state.value
        return d


@dataclass(frozen=True)
class SubsystemStates:
    application_lifecycle: str = "RUNNING"
    active_job_state: str = "IDLE"
    microphone_capture: str = "IDLE"
    recognition_worker: str = "IDLE"
    planner_worker: str = "IDLE"
    desktop_input_ownership: str = "FREE"
    verification: str = "IDLE"
    speech_synthesis: str = "IDLE"
    audio_playback: str = "IDLE"
    emergency_stop_latch: str = "CLEAR"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
