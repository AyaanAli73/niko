# Response Template Reference & Security Contract (Phase 07, Part 7.3)

## 1. Versioned Multilingual Registries (`config/responses/`)
- Locale files: `en.json`, `hi.json`, `hinglish.json`.
- Template schema: `template_id`, `response_kind` (17 `ResponseKind` categories), `personality`, `operation_family`, `required_facts`, `variants` (`display_template`, `speech_template`).

## 2. Evidence-Based Outcome Mapping (`jarvis_lite/responses/result_adapter.py`)
- `VERIFIED` / `ADJUSTED_VALUE_VERIFIED` -> `VERIFIED_SUCCESS` (reports observed values when adjusted).
- `ALREADY_IN_REQUESTED_STATE` -> `ALREADY_COMPLETED`.
- `DRY_RUN_COMPLETED` -> `INFORMATION` (`"Preview only: ..."`).
- `INPUT_SUBMITTED` -> `REQUEST_SUBMITTED` (does not claim verified effect).
- `UNVERIFIED` (`VIDEO_PAGE_OPENED_PLAYBACK_PENDING`, etc.) -> `UNVERIFIED_RESULT`.
- `PARTIALLY_EXECUTED` -> `PARTIAL_SUCCESS` (preserves completed & remaining counts).
- `CANCELLED` -> `CANCELLED` (distinguishes `CLEANUP_FAILED` uncertainty cleanly).
- `TIMEOUT`, `PERMISSION_DENIED`, `FEATURE_DISABLED`, `TARGET_AMBIGUOUS`, `FAILED` -> dedicated error/clarification/denial categories.

## 3. Template & Privacy Security
- Only restricted `{identifier}` placeholders are permitted (`render_safe_template`); attribute access (`{a.__class__}`), Python formatting/eval, duplicate IDs, and SSML tags fail validation cleanly while preserving the last valid template registry on reload error.
- `sanitize_untrusted_text` and `classify_and_scan_protected_spans` strip tracebacks, SSML tags, private local paths, passwords, and API tokens before speech rendering.
- `render_confirmation` refuses expired or consumed pending confirmations cleanly (`speech_eligible = false`, `requires_confirmation = false`).
