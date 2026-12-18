# Browser Recovery & Manual Handover Architecture (Phase 03, Part 3.5)

## Core Policies
- **Mutation Replay Prevention**: `browser_reliability.max_mutation_retries = 0` is mandatory in configuration and `evaluate_recovery_policy(...)`. Failed or verification-timed-out mutations (`navigate`, clicks, tab creation/close, seek, volume adjustments) are NEVER automatically replayed.
- **Bounded Read-Only Retries**: Read-only inspection helpers may retry up to `max_read_only_retries = 1` within remaining monotonic deadline and cooperative cancellation checks.
- **Partial Execution Preservation**: When `browser.play_result(index=1)` opens and verifies a video destination but playback stalls or lacks media, JARVIS reports `VIDEO_PAGE_OPENED_PLAYBACK_PENDING` / `CONTENT_UNAVAILABLE` with `destination_verified = true`, `playback_verified = false`, rather than erasing completed work or claiming full success.
- **Manual Handover (`ManualHandoverManager`)**: Login (`LOGIN_REQUIRED`), consent (`CONSENT_REQUIRED`), CAPTCHA (`CAPTCHA_OR_CHALLENGE`), and TLS warnings pause automation, preserve the managed tab, and bind handover validity strictly to `session_id`, `page_id`, `navigation_generation`, and `handover_expiry_seconds = 300`.
- **Explicit Continuation (`browser.recovery_reinspect`)**: Checking page state after user action reclassifies the live DOM without replaying the prior mutation or auto-granting new permissions.
- **Authorized Session Restart (`browser.recovery_restart_session`)**: Closes only JARVIS-owned browser sessions/ephemeral profiles after explicit confirmation (`CONFIRMATION_REQUIRED`) while leaving user Chrome/Edge processes untouched.
