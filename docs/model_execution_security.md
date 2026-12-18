# JARVIS Lite — Model Execution Security Architecture (Part 5.3)

## Core Trust Invariants
1. **Model Output Is Strictly Untrusted**: The local `llama-server.exe` process runs inference only (`allow_runtime_native_tools = false`, loopback `127.0.0.1` only). It has zero direct access to Win32 APIs, Playwright, or filesystem mutations.
2. **Rules-First Precedence & Non-Bypass**: Negations (`Chrome mat kholo`), invalid targets, denied permissions, disabled features, and router-identified ambiguities never fall back to AI retries.
3. **Immutable Candidate Snapshots**: Each proposal can select **only** a `tool_id` present in that request's SHA-256 `catalog_hash` snapshot. Mid-session policy changes immediately invalidate stale proposals (`AI_CATALOG_STALE`).
4. **No Fuzzy Tool Repair**: Unknown/fabricated tool identifiers (`AI_TOOL_UNKNOWN`) and excluded capabilities (`AI_TOOL_NOT_ELIGIBLE`) are always rejected without string similarity substitution.
5. **Intent & Argument Grounding**:
   - `IntentGuard` prevents informational/how-to/hypothetical prompts (`What is Python?`, `Explain how to open Chrome`) and negated prompts from dispatching `action` proposals (`AI_INTENT_MISMATCH`).
   - `evaluate_argument_grounding` enforces verbatim literal preservation (`extract_quoted_spans`), explicit numeric faithfulness (`Volume 40` != `80%`), and ambiguous reference checks (`Open my editor` -> `AI_ARGUMENT_NOT_GROUNDED`).
6. **Precedence of Safest Execution Mode**:
   - `[ai].automatic_action_execution` must remain `false`.
   - `[ai.planner].enabled = false` or `[ai.planner].execution_mode = "preview_only"` enforces strict `PREVIEW_ONLY` (`AI_EXECUTION_DISABLED`).
   - `[ai.planner].execution_mode = "confirm_each_action"` issues single-use 60s confirmations (`ToolConfirmationCoordinator` + `PendingAIProposal`) bound to `session_id`, `tool_id`, `arguments_hash`, `target_evidence`, `catalog_hash`, and `policy_revision`.
7. **Evidence-Grounded Replies**: `format_proposal_outcome_message` constructs replies strictly from observed `ActionResult` outcomes (`VERIFIED`, `INPUT_SUBMITTED`, `UNVERIFIED`, `PARTIALLY_EXECUTED`, `PERMISSION_DENIED`, `CANCELLED`).
8. **Privacy**: `log_planner_event` records metadata only (`log_model_proposals = false`, `log_prompts = false`, `log_generated_text = false`).
