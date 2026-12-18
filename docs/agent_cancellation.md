# Agent Cancellation & Emergency Stop (Phase 09, Part 9.1)

## Distinct Controls
- **Stop Speaking (`stop_speaking`)**: Invalidates active speech generation without cancelling completed desktop actions.
- **Cancel Current Job (`cancel_current_job`)**: Cooperatively sets `cancel_event`, enters `CANCELLING`, stops speech, and finalizes `CANCELLED` (returns `NO_ACTIVE_JOB` when idle).
- **Emergency Stop (`AgentEmergencyStopCoordinator`)**: Independent latch bypassing normal queues and AI inference; rejects new admission (`EMERGENCY_STOP_ACTIVE`), cancels active work, stops speech, suspends mic, and requires explicit approval + verified cleanup (`CLEANUP_UNVERIFIED` otherwise) to reset without replaying cancelled jobs.
