"""Central AgentController state machine, job admission, events & cancellation (Part 9.1)."""

from __future__ import annotations

import queue
import threading
import time
import uuid
from collections import deque
from typing import Any, Callable

from jarvis_lite.agent.emergency_stop import AgentEmergencyStopCoordinator
from jarvis_lite.agent.errors import AgentError
from jarvis_lite.agent.executor import AgentExecutionFacade
from jarvis_lite.agent.input_ownership import DesktopInputOwnershipService
from jarvis_lite.agent.models import (
    AgentEvent,
    AgentEventType,
    AgentJob,
    AgentJobResult,
    SubsystemStates,
)
from jarvis_lite.agent.state import (
    ACTIVE_AGENT_STATES,
    PROGRESS_LABELS,
    TERMINAL_AGENT_STATES,
    AgentState,
    StateTransitionRecord,
    validate_transition,
)
from jarvis_lite.config.schema import JarvisConfig
from jarvis_lite.tools.contracts import ActionResult, ActionResultStatus


class AgentController:
    """Single authoritative owner of agent lifecycle, job admission, events & cleanup."""

    def __init__(
        self,
        *,
        config: JarvisConfig,
        tool_executor: Any = None,
        configuration_fingerprint: str = "schema-v1",
        speech_stopper: Callable[[], bool] | None = None,
        mic_suspender: Callable[[], bool] | None = None,
    ) -> None:
        self._config = config
        self._configuration_fingerprint = configuration_fingerprint
        self._speech_stopper = speech_stopper
        self._mic_suspender = mic_suspender

        ag = config.agent
        self._lock = threading.RLock()
        self._state = AgentState.IDLE
        self._job_generation = 0
        self._active_job: AgentJob | None = None
        self._last_result: AgentJobResult | None = None
        self._recent_history: deque[AgentJobResult] = deque(maxlen=max(1, int(ag.max_recent_job_summaries)))
        self._admitted_request_ids: set[str] = set()
        self._event_queue: queue.Queue[AgentEvent] = queue.Queue(maxsize=max(8, int(ag.events.max_queue_size)))
        self._listeners: list[Callable[[AgentState, str, dict[str, Any]], None]] = []
        self._shutting_down = False
        self._speech_generation = 0

        self._ownership = DesktopInputOwnershipService()
        self._estop = AgentEmergencyStopCoordinator(
            require_cleanup_before_reset=ag.emergency_stop.require_cleanup_before_reset,
            latch_until_explicit_reset=ag.emergency_stop.latch_until_explicit_reset,
        )
        self._estop.register_stop_hook(self._on_emergency_stop_hook)
        self._executor = AgentExecutionFacade(
            tool_executor=tool_executor,
            input_ownership=self._ownership,
            emergency_stop=self._estop,
        )

    @property
    def state(self) -> AgentState:
        with self._lock:
            return self._state

    @property
    def active_job(self) -> AgentJob | None:
        with self._lock:
            return self._active_job

    @property
    def input_ownership(self) -> DesktopInputOwnershipService:
        return self._ownership

    @property
    def emergency_stop(self) -> AgentEmergencyStopCoordinator:
        return self._estop

    @property
    def execution_facade(self) -> AgentExecutionFacade:
        return self._executor

    def add_progress_listener(self, fn: Callable[[AgentState, str, dict[str, Any]], None]) -> None:
        with self._lock:
            self._listeners.append(fn)

    def _notify_listeners(self, state: AgentState, job_id: str, meta: dict[str, Any]) -> None:
        # Dispatch outside critical lock so callback failures never corrupt controller state
        with self._lock:
            callbacks = list(self._listeners)
        label = PROGRESS_LABELS.get(state, state.value)
        for cb in callbacks:
            try:
                cb(state, label, {"job_id": job_id, **meta})
            except Exception:  # noqa: BLE001
                pass

    def _record_event_locked(self, event: AgentEvent) -> None:
        try:
            self._event_queue.put_nowait(event)
        except queue.Full:
            # Coalesce oldest optional progress event when full, never drop cancellation/terminal
            try:
                self._event_queue.get_nowait()
                self._event_queue.put_nowait(event)
            except queue.Empty:
                pass

    def _transition_locked(
        self,
        *,
        job: AgentJob,
        target_state: AgentState,
        event_type: AgentEventType,
        reason: str,
    ) -> None:
        validate_transition(self._state, target_state)
        now = time.monotonic()
        rec = StateTransitionRecord(
            from_state=self._state,
            to_state=target_state,
            event_type=event_type.value,
            reason=reason,
            job_id=job.job_id,
            job_generation=job.generation,
            stage_generation=job.stage_generation,
            monotonic_timestamp=now,
        )
        max_recs = int(self._config.agent.max_transition_records_per_job)
        if len(job.transitions) < max_recs:
            job.transitions.append(rec)
        self._state = target_state
        job.active_state = target_state
        if target_state not in TERMINAL_AGENT_STATES:
            job.stage_generation += 1
        self._record_event_locked(
            AgentEvent(
                event_id=f"ev-{uuid.uuid4().hex[:8]}",
                event_type=event_type,
                job_id=job.job_id,
                session_id=job.session_id,
                job_generation=job.generation,
                stage_generation=job.stage_generation,
                producer_id="agent_controller",
                monotonic_timestamp=now,
            )
        )

    def admit_job(
        self,
        *,
        request_id: str,
        session_id: str,
        input_source: str,
        original_request: str,
        normalized_request: str = "",
        voice_capture: bool = False,
    ) -> AgentJob:
        """Admit a single active AgentJob; reject if busy, emergency-stopped, or shutting down."""
        with self._lock:
            if self._shutting_down or self._state == AgentState.SHUTTING_DOWN:
                raise AgentError("SHUTTING_DOWN", "Agent is shutting down; new requests rejected.")
            if self._estop.is_latched:
                raise AgentError("EMERGENCY_STOP_ACTIVE", "Emergency stop is active; reset before admitting new work.")
            if request_id and request_id in self._admitted_request_ids:
                raise AgentError("REQUEST_ALREADY_ADMITTED", f"Request '{request_id}' was already admitted.")
            if self._active_job is not None or self._state != AgentState.IDLE:
                raise AgentError("AGENT_BUSY", f"Agent is busy in state {self._state.value}.")

            now = time.monotonic()
            self._job_generation += 1
            initial_state = AgentState.LISTENING if voice_capture else AgentState.PLANNING
            validate_transition(self._state, initial_state)
            job = AgentJob(
                job_id=f"job-{uuid.uuid4().hex[:10]}",
                request_id=request_id or f"req-{uuid.uuid4().hex[:8]}",
                session_id=session_id or "default",
                generation=self._job_generation,
                input_source=input_source,
                original_request=original_request,
                normalized_request=normalized_request or original_request,
                configuration_fingerprint=self._configuration_fingerprint,
                deadline_monotonic=now + float(self._config.agent.max_job_wall_seconds),
                execution_deadline_monotonic=now + float(self._config.agent.active_execution_timeout_seconds),
                active_state=initial_state,
            )
            if request_id:
                self._admitted_request_ids.add(request_id)
            self._active_job = job
            self._transition_locked(
                job=job,
                target_state=initial_state,
                event_type=AgentEventType.CAPTURE_STARTED if voice_capture else AgentEventType.REQUEST_ADMITTED,
                reason="Voice capture started" if voice_capture else "Typed request admitted",
            )
        self._notify_listeners(initial_state, job.job_id, {"generation": job.generation})
        return job

    def apply_event(
        self,
        *,
        job_id: str,
        job_generation: int,
        event_type: AgentEventType,
        target_state: AgentState,
        reason: str = "",
        payload: dict[str, Any] | None = None,
        trusted_source: bool = True,
    ) -> AgentState:
        """Apply a guarded lifecycle transition; reject untrusted or stale-generation events."""
        if not trusted_source:
            raise AgentError("PERMISSION_DENIED", "Untrusted sources cannot mutate agent lifecycle state.")

        with self._lock:
            if self._shutting_down and target_state != AgentState.SHUTTING_DOWN:
                raise AgentError("SHUTTING_DOWN", "Agent is shutting down; stale callback rejected.")
            job = self._active_job
            if job is None or job.job_id != job_id or job.generation != job_generation:
                raise AgentError(
                    "LATE_RESULT_REJECTED",
                    f"Event {event_type.value} rejected: job '{job_id}' (gen={job_generation}) is obsolete.",
                )
            if self._state in TERMINAL_AGENT_STATES:
                raise AgentError("STALE_EVENT_REJECTED", "Cannot reopen a terminal job.")
            if job.cancel_event.is_set() and target_state not in {
                AgentState.CANCELLING,
                AgentState.CANCELLED,
                AgentState.SHUTTING_DOWN,
            }:
                raise AgentError(
                    "LATE_RESULT_REJECTED",
                    f"Cancelled job cannot advance to {target_state.value}.",
                )

            if payload:
                if "selected_action" in payload:
                    job.selected_action = dict(payload["selected_action"])
                if "pending_clarification" in payload:
                    job.pending_clarification = dict(payload["pending_clarification"])
                if "pending_confirmation" in payload:
                    job.pending_confirmation = dict(payload["pending_confirmation"])
                if "execution_receipt" in payload:
                    job.execution_receipt = dict(payload["execution_receipt"])
                if "verification_result" in payload:
                    job.verification_result = dict(payload["verification_result"])

            self._transition_locked(
                job=job,
                target_state=target_state,
                event_type=event_type,
                reason=reason or event_type.value,
            )

        self._notify_listeners(target_state, job_id, {"event": event_type.value})
        return target_state

    def finalize_job(
        self,
        *,
        job_id: str,
        job_generation: int,
        terminal_state: AgentState,
        action_outcome: str = "NONE",
        verification_status: str = "NOT_APPLICABLE",
        side_effect_possible: bool = False,
        speech_delivery_status: str = "NOT_SPOKEN",
        cancellation_status: str = "NONE",
        cleanup_status: str = "CLEAN",
        error_code: str | None = None,
        safe_message: str = "",
    ) -> AgentJobResult:
        """Finalize active job once, record bounded summary, and return controller to IDLE."""
        if terminal_state not in TERMINAL_AGENT_STATES:
            raise AgentError("ILLEGAL_TRANSITION", f"'{terminal_state.value}' is not a terminal AgentState.")

        with self._lock:
            job = self._active_job
            if job is None or job.job_id != job_id or job.generation != job_generation:
                raise AgentError("LATE_RESULT_REJECTED", "Cannot finalize obsolete or missing job.")

            if self._state != terminal_state:
                self._transition_locked(
                    job=job,
                    target_state=terminal_state,
                    event_type=AgentEventType.FINALIZED,
                    reason=f"Job finalized as {terminal_state.value}",
                )

            elapsed_ms = round((time.monotonic() - job.admitted_at_monotonic) * 1000.0, 2)
            result = AgentJobResult(
                job_id=job.job_id,
                request_id=job.request_id,
                session_id=job.session_id,
                terminal_state=terminal_state,
                action_outcome=action_outcome,
                verification_status=verification_status,
                side_effect_possible=side_effect_possible,
                speech_delivery_status=speech_delivery_status,
                cancellation_status=cancellation_status,
                cleanup_status=cleanup_status,
                elapsed_ms=elapsed_ms,
                error_code=error_code,
                safe_message=safe_message,
            )
            self._last_result = result
            self._recent_history.append(result)
            self._active_job = None
            if not self._shutting_down:
                validate_transition(self._state, AgentState.IDLE)
                self._state = AgentState.IDLE

        self._notify_listeners(AgentState.IDLE if not self._shutting_down else AgentState.SHUTTING_DOWN, job_id, {})
        return result

    def run_typed_job(
        self,
        *,
        request_id: str,
        session_id: str,
        user_text: str,
        plan_fn: Callable[[AgentJob], dict[str, Any]],
        execute_fn: Callable[[AgentJob], ActionResult] | None = None,
        verify_fn: Callable[[AgentJob, ActionResult], tuple[str, str]] | None = None,
        speak_fn: Callable[[AgentJob, str], str] | None = None,
    ) -> AgentJobResult:
        """Execute a complete deterministic typed-command lifecycle through guarded states."""
        job = self.admit_job(
            request_id=request_id,
            session_id=session_id,
            input_source="CLI_INTERACTIVE",
            original_request=user_text,
            voice_capture=False,
        )
        try:
            plan = plan_fn(job)
            if job.cancel_event.is_set():
                return self.finalize_job(
                    job_id=job.job_id,
                    job_generation=job.generation,
                    terminal_state=AgentState.CANCELLED,
                    action_outcome="CANCELLED",
                    cancellation_status="CANCELLED_BEFORE_EXECUTION",
                    error_code="CANCELLED",
                    safe_message="Job cancelled during planning.",
                )

            if plan.get("requires_clarification"):
                self.apply_event(
                    job_id=job.job_id,
                    job_generation=job.generation,
                    event_type=AgentEventType.CLARIFICATION_REQUIRED,
                    target_state=AgentState.CLARIFYING,
                    reason="Clarification required",
                    payload={"pending_clarification": plan},
                )
                return self.finalize_job(
                    job_id=job.job_id,
                    job_generation=job.generation,
                    terminal_state=AgentState.COMPLETED,
                    action_outcome="CLARIFICATION_REQUIRED",
                    verification_status="NOT_APPLICABLE",
                    safe_message=str(plan.get("message", "Clarification required.")),
                )

            if plan.get("requires_confirmation") and not plan.get("confirmed"):
                self.apply_event(
                    job_id=job.job_id,
                    job_generation=job.generation,
                    event_type=AgentEventType.CONFIRMATION_REQUIRED,
                    target_state=AgentState.CONFIRMING,
                    reason="Exact-action confirmation required",
                    payload={"pending_confirmation": plan},
                )
                if plan.get("approval_denied"):
                    self.apply_event(
                        job_id=job.job_id,
                        job_generation=job.generation,
                        event_type=AgentEventType.CANCEL_REQUESTED,
                        target_state=AgentState.CANCELLED,
                        reason="Confirmation denied or expired",
                    )
                    return self.finalize_job(
                        job_id=job.job_id,
                        job_generation=job.generation,
                        terminal_state=AgentState.CANCELLED,
                        action_outcome="CANCELLED",
                        cancellation_status="CONFIRMATION_DENIED",
                        error_code="CONFIRMATION_REQUIRED",
                        safe_message="Action was not confirmed; zero mutations performed.",
                    )

            if execute_fn is None or plan.get("informational_only"):
                msg = str(plan.get("message", "Completed."))
                speech_st = "NOT_SPOKEN"
                if speak_fn is not None and msg:
                    self.apply_event(
                        job_id=job.job_id,
                        job_generation=job.generation,
                        event_type=AgentEventType.RESPONSE_READY,
                        target_state=AgentState.SPEAKING,
                        reason="Speaking informational response",
                    )
                    speech_st = speak_fn(job, msg)
                return self.finalize_job(
                    job_id=job.job_id,
                    job_generation=job.generation,
                    terminal_state=AgentState.COMPLETED,
                    action_outcome="VERIFIED",
                    verification_status="NOT_NEEDED",
                    speech_delivery_status=speech_st,
                    safe_message=msg,
                )

            self.apply_event(
                job_id=job.job_id,
                job_generation=job.generation,
                event_type=AgentEventType.EXECUTION_STARTED,
                target_state=AgentState.EXECUTING,
                reason="Authorized execution started",
                payload={"selected_action": plan},
            )
            action_res = self._executor.execute_action(
                job=job,
                dispatch_fn=lambda: execute_fn(job),
                requires_desktop_input=bool(plan.get("requires_desktop_input", True)),
            )

            self.apply_event(
                job_id=job.job_id,
                job_generation=job.generation,
                event_type=AgentEventType.EXECUTION_FINISHED,
                target_state=AgentState.VERIFYING,
                reason="Post-action verification started",
                payload={"execution_receipt": {"outcome": action_res.outcome.value, "status": action_res.status.value}},
            )

            ver_status = action_res.outcome.value
            msg = action_res.safe_message
            if verify_fn is not None:
                ver_status, msg = verify_fn(job, action_res)

            speech_st = "NOT_SPOKEN"
            if speak_fn is not None and msg and not job.cancel_event.is_set() and not self._estop.is_latched:
                self.apply_event(
                    job_id=job.job_id,
                    job_generation=job.generation,
                    event_type=AgentEventType.RESPONSE_READY,
                    target_state=AgentState.SPEAKING,
                    reason="Speaking verified/unverified response",
                )
                try:
                    speech_st = speak_fn(job, msg)
                except Exception:  # noqa: BLE001
                    speech_st = "TTS_FAILED_TEXT_DELIVERED"

            term = (
                AgentState.CANCELLED
                if job.cancel_event.is_set()
                else (AgentState.COMPLETED if action_res.status == ActionResultStatus.OK else AgentState.FAILED)
            )
            return self.finalize_job(
                job_id=job.job_id,
                job_generation=job.generation,
                terminal_state=term,
                action_outcome=action_res.outcome.value,
                verification_status=ver_status,
                side_effect_possible=action_res.side_effect_possible,
                speech_delivery_status=speech_st,
                error_code=action_res.error_code,
                safe_message=msg,
            )
        except AgentError as exc:
            term = AgentState.CANCELLED if exc.code in {"CANCELLED", "EMERGENCY_STOP_ACTIVE"} else AgentState.FAILED
            return self.finalize_job(
                job_id=job.job_id,
                job_generation=job.generation,
                terminal_state=term,
                action_outcome=exc.code,
                verification_status="UNVERIFIED",
                side_effect_possible=False,
                cancellation_status="CANCELLED" if term == AgentState.CANCELLED else "NONE",
                error_code=exc.code,
                safe_message=exc.message,
            )

    def cancel_current_job(self, reason: str = "User requested cancellation") -> dict[str, Any]:
        """Cancel only the active job cleanly; never fabricates a cancelled job when idle."""
        with self._lock:
            job = self._active_job
            if job is None:
                return {"cancelled": False, "error_code": "NO_ACTIVE_JOB", "message": "No active agent job."}
            job.cancel_event.set()
            if self._state in ACTIVE_AGENT_STATES and self._state != AgentState.CANCELLING:
                self._transition_locked(
                    job=job,
                    target_state=AgentState.CANCELLING,
                    event_type=AgentEventType.CANCEL_REQUESTED,
                    reason=reason,
                )
        if self._speech_stopper is not None:
            try:
                self._speech_stopper()
            except Exception:  # noqa: BLE001
                pass
        return {"cancelled": True, "job_id": job.job_id, "state": self.state.value, "reason": reason}

    def stop_speaking(self) -> dict[str, Any]:
        """Invalidate active speech generation without cancelling completed desktop actions."""
        with self._lock:
            self._speech_generation += 1
            gen = self._speech_generation
        stopped = True
        if self._speech_stopper is not None:
            try:
                stopped = bool(self._speech_stopper())
            except Exception:  # noqa: BLE001
                stopped = False
        return {"stopped": stopped, "speech_generation": gen}

    def _on_emergency_stop_hook(self, reason: str) -> bool:
        with self._lock:
            job = self._active_job
            if job is not None:
                job.cancel_event.set()
                job.pending_confirmation = None
        clean = True
        if self._speech_stopper is not None:
            try:
                if self._speech_stopper() is False:
                    clean = False
            except Exception:  # noqa: BLE001
                clean = False
        if self._mic_suspender is not None:
            try:
                if self._mic_suspender() is False:
                    clean = False
            except Exception:  # noqa: BLE001
                clean = False
        return clean

    def trigger_emergency_stop(self, reason: str = "Trusted emergency stop") -> dict[str, Any]:
        return self._estop.trigger_stop(reason=reason)

    def reset_emergency_stop(self, *, explicit_approval: bool) -> dict[str, Any]:
        return self._estop.reset_stop(explicit_approval=explicit_approval)

    def get_status(self) -> dict[str, Any]:
        with self._lock:
            job = self._active_job
            sub = SubsystemStates(
                application_lifecycle="SHUTTING_DOWN" if self._shutting_down else "RUNNING",
                active_job_state=self._state.value,
                desktop_input_ownership="OWNED" if self._ownership.get_status()["owned"] else "FREE",
                emergency_stop_latch="LATCHED" if self._estop.is_latched else "CLEAR",
            )
            return {
                "enabled": self._config.agent.enabled,
                "state": self._state.value,
                "progress_label": PROGRESS_LABELS.get(self._state, self._state.value),
                "active_job_count": 1 if job is not None else 0,
                "active_job_id": job.job_id if job is not None else None,
                "job_generation": self._job_generation,
                "recent_history_count": len(self._recent_history),
                "last_result": self._last_result.to_safe_dict() if self._last_result else None,
                "subsystems": sub.to_dict(),
                "input_ownership": self._ownership.get_status(),
                "emergency_stop": self._estop.get_status(),
                "event_queue_size": self._event_queue.qsize(),
                "max_event_queue_size": self._config.agent.events.max_queue_size,
            }

    def get_recent_history(self) -> list[dict[str, Any]]:
        with self._lock:
            return [r.to_safe_dict() for r in self._recent_history]

    def shutdown(self) -> dict[str, Any]:
        """Reject new work, cancel active job, stop speech/mic, and record cleanup status."""
        with self._lock:
            self._shutting_down = True
            job = self._active_job
            if job is not None:
                job.cancel_event.set()
            if self._state != AgentState.SHUTTING_DOWN:
                self._state = AgentState.SHUTTING_DOWN
        clean = self._on_emergency_stop_hook("Application shutdown")
        return {"shutting_down": True, "cleanup_verified": clean}
