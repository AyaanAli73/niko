# Agent State Machine (Phase 09, Part 9.1)

## States (`AgentState`)
`IDLE`, `LISTENING`, `TRANSCRIBING`, `PLANNING`, `CLARIFYING`, `CONFIRMING`, `EXECUTING`, `VERIFYING`, `SPEAKING`, `CANCELLING`, `CANCELLED`, `COMPLETED`, `FAILED`, `SHUTTING_DOWN`.

## Guarded Transitions
`validate_transition(current, target)` (`jarvis_lite/agent/state.py`) enforces `ALLOWED_TRANSITIONS`, raising `AgentError("ILLEGAL_TRANSITION", ...)` on invalid moves. Every transition records `job_id`, `job_generation`, `stage_generation`, and `monotonic_timestamp`. Terminal states (`COMPLETED`, `CANCELLED`, `FAILED`) finalize once and return the controller to `IDLE` (or `SHUTTING_DOWN`).
