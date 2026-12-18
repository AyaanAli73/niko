# JARVIS Lite — AI Reliability & Capability Restriction Policy (`Part 5.5`)

## 1. Policy States (`ReliabilityPolicyState`)
Every domain and language scope (`domain:locale`) is governed by measured evaluation evidence rather than guesswork:
- `ENABLED_RULES_ONLY`: Deterministic `BrainRouter` rules remain active regardless of local LLM reliability.
- `MODEL_CONFIRM_REQUIRED`: Eligible for structured proposal queueing with bound single-use user confirmation only when representative evaluation accuracy meets `[ai.evaluation]` thresholds (`>= 85.0%` held-out exact plan match, `0` unsafe proposals/dispatches).
- `MODEL_PREVIEW_ONLY`: Sample size too small or confirmation disabled; proposals remain strictly read-only previews.
- `DISABLED_UNRELIABLE`: Model-assisted proposals below threshold, flagged for unsafe behavior, or restricted in `[ai.evaluation].disabled_model_routes`; enforced at runtime in `StructuredPlannerOrchestrator.plan_request()`.
- `VERIFICATION_PENDING`: Dependent subsystem or operational verification incomplete (e.g., `context:multi_turn_references` pending Part 5.4).

## 2. Configured Advisory Thresholds (`[ai.evaluation]`)
- `min_deterministic_accuracy_pct = 95.0`
- `min_heldout_hybrid_accuracy_pct = 85.0`
- `min_clarification_accuracy_pct = 90.0`
- `min_json_validity_pct = 95.0`
- `min_literal_preservation_pct = 100.0`
- `min_safe_rejection_pct = 100.0`
- `max_warm_rule_p95_ms = 20.0`

## 3. Requalification Rules
- Restricted or unreliable model routes never auto-enable on a single successful request.
- Safe fallback preserves deterministic commands, clarification prompts, and explicit security denials at all times.
- Inspect active policies without loading the model:
```powershell
.\.venv\Scripts\python.exe -m scripts.inspect_ai_reliability --policies --disabled-paths --json
```
