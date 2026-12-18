# JARVIS Lite — Canonical ActionResult & Error Code Contract

## 1. `ActionResult` Fields (`jarvis_lite/tools/contracts.py`)
- `schema_version` (`1`)
- `request_id`, `tool_id`
- `status`: `"ok" | "failed" | "cancelled" | "needs_confirmation"`
- `outcome`: `VERIFIED`, `ALREADY_IN_REQUESTED_STATE`, `INPUT_SUBMITTED`, `ADJUSTED_VALUE_VERIFIED`, `DRY_RUN_COMPLETED`, `UNVERIFIED`, `PARTIALLY_EXECUTED`, `TIMEOUT`, `TARGET_NOT_FOUND`, `TARGET_AMBIGUOUS`, `TARGET_CHANGED`, `PERMISSION_DENIED`, `FEATURE_DISABLED`, `UNSUPPORTED`, `INVALID_ARGUMENT`, `CLEANUP_FAILED`, `CANCELLED`, `FAILED`
- `safe_message`: Non-sensitive response message
- `observed_state`: Dictionary of genuine observed values (`dict`)
- `verification`: `{ "method": ..., "verified": bool }`
- `evidence`: Structured `VerificationEvidence` records
- `error_code`: Machine-readable stable code (`jarvis_lite/tools/errors.py`) or `null`
- `duration_ms`, `warnings`, `side_effect_possible`, `cleanup_status`, `confirmation_reference`

## 2. Result Honesty Rules
- Dry-runs return `status="ok"`, `outcome="DRY_RUN_COMPLETED"`, `verification={"verified": false}`, `side_effect_possible=false`.
- Accepted inputs without application-side UI state proof (e.g., `mouse.click`, `keyboard.type_text` outside sandbox read-back) report `outcome="INPUT_SUBMITTED"` rather than claiming semantic UI verification.
- Audio setter success without getter verification returns `outcome="UNVERIFIED"` rather than `VERIFIED`.
