# Phase 05, Part 5.3 — Structured AI Action Schema, Compact Tool Catalog & Secure Hybrid Tool Execution

**Task ID:** `JARVIS-P05-003`  
**Status:** Implemented and verified against live `Qwen2.5-0.5B-Instruct (Q4_K_M)` + `llama-server.exe` (`b13171`) on Windows 11 x64 CPU (`AVX2`).

## 1. Delivered Modules & Capabilities
- **Structured AI Planning Package (`jarvis_lite/brain/planning/`)**:
  - `errors.py`: Standardized typed planning error codes (`AI_PROPOSAL_INVALID_JSON`, `AI_PROPOSAL_SCHEMA_INVALID`, `AI_PROPOSAL_UNKNOWN_TOOL`, `AI_ARGUMENT_INVALID`, `AI_UNGROUNDED_ARGUMENT`, `AI_INTENT_MISMATCH`, `AI_AUTHORIZATION_REQUIRED`, `AI_CONFIRMATION_EXPIRED`, `AI_EXECUTION_FAILED`, `AI_EXECUTION_CANCELLED`, etc.).
  - `action_schema.py`: Frozen `AIProposal` v1 dataclass contract supporting strictly four response kinds (`action`, `clarification`, `answer`, `unsupported`) plus canonical JSON Schema export (`schema_version: 1`).
  - `tool_catalog.py`: Deterministic catalog builder filtering the canonical `ToolRegistry` (`145` total registered tools -> `34` eligible operational tools, `111` excluded: `power.*`, `keyboard.*`, `mouse.*`, `text.*`, mutating `files.create_*/rename_*/append_*/replace_*`, `windows.close`).
  - `catalog_selector.py`: `CandidateSelector` capping candidate lists at up to `3` per category to preserve multi-domain alternatives while respecting compact token budgets, paired with immutable SHA-256 `CandidateCatalogSnapshot` digests.
  - `prompt_builder.py`: `PlannerPromptBuilder` + `validate_few_shot_examples` embedding compact candidate descriptions, strict JSON output instructions, and verified multilingual few-shot examples.
  - `structured_generation.py`: Live runtime capability probing (`probe_structured_generation`, testing 7 targeted edge cases including JSON Schema strict adherence and `finish_reason="length"` truncation) and `StructuredGenerator` using `response_format={"type": "json_schema", "json_schema": {"strict": True, ...}}` at `temperature=0.0` with at most one syntax/schema retry.
  - `strict_json.py` & `proposal_parser.py`: Strict raw JSON decoding (rejecting markdown/prose wrappers, duplicate keys, NaN/Infinity, and oversized payloads) and strict `AIProposal` parsing.
  - `intent_guard.py`: Enforces intent alignment—blocking negations, informational/how-to questions, and casual non-request queries while permitting polite request phrasings (e.g., `"Could you ...?"`).
  - `argument_grounding.py`: Evaluates `evaluate_argument_grounding`, preserving literal quoted payloads verbatim, verifying explicit numeric matches, validating resolved `AliasResolutionResult` aliases, and rejecting ambiguous single-choice guesses.
  - `proposal_validator.py`: Independent 18-step deterministic `ProposalValidator` validating JSON structure, schema version, candidate snapshot digest membership, `ToolRegistry` lookup, argument schema validation, intent guard, and argument grounding.
  - `authorization.py`: `AIAuthorizationManager` + `resolve_effective_execution_mode` issuing session-bound, single-use `PendingAIProposal` tokens (`60s` expiry) integrated with `ToolConfirmationCoordinator`.
  - `execution_bridge.py`: `AIExecutionBridge` translating confirmed `AIProposal` items into canonical `ToolRequest` calls through `ToolExecutor` (`ActionResult`).
  - `response_formatter.py`, `diagnostics.py`, `__init__.py`: `StructuredPlannerOrchestrator` wiring candidate selection, prompt building, generation, validation, authorization, and execution reporting without mutating rules-first routing.
- **Configuration, Router, Command Shell, CLI & Health Integration**:
  - Central `[ai.planner]` configuration (`AIPlannerConfig` in `jarvis_lite/config/`) enforcing `rules_first = true`, `preserve_literal_arguments = true`, `require_intent_grounding = true`, `require_argument_grounding = true`, `reject_unknown_tools = true`, `allow_fuzzy_tool_resolution = false`, `allow_nested_workflows = false`, `allow_runtime_native_tools = false`, `allow_automatic_mutation_retry = false`, `log_model_proposals = false`, `max_proposal_actions = 1`, and `execution_mode in {"preview_only", "confirm_each_action"}` (`[ai].enabled = true`, `[ai.planner].enabled = false` by default).
  - `LocalInferenceClient.chat_completion(..., response_format=..., grammar=...)` and `LocalModelService.generate_structured(...)` in `jarvis_lite/brain/local_model/`.
  - `BrainRouter.route(..., allow_planner_fallback=True)` & `plan_with_model` in `jarvis_lite/brain/router.py` preserving deterministic rules-first priority.
  - Planner lifecycle commands (`planner.status`, `planner.pending`, `planner.confirm`, `planner.cancel`) in `jarvis_lite/commands/handlers/planner_commands.py`, `CommandService.process_text` confirmation queue integration, `--plan-only` CLI flag in `jarvis_lite/interface/cli.py`, `JarvisApplication.shutdown()` session cleanup, and `ai_planner` `ComponentHealth` check in `jarvis_lite/core/health.py`.
- **Developer Tools, Corpus Fixtures, Suites & Documentation**:
  - Scripts: `scripts/inspect_planner.py`, `scripts/inspect_ai_catalog.py`, `scripts/validate_ai_proposal.py`, `scripts/planner_smoke_test.py`, `scripts/benchmark_planner.py`, `scripts/planner_quality_gate.py`.
  - Fixtures: `tests/fixtures/planning/{valid_proposals.jsonl,invalid_proposals.jsonl,planner_cases.jsonl}` (`6` valid proposals, `19` invalid cases, `12` evaluation cases).
  - Automated suites (11 modules, `52 passed` on targeted run): `tests/test_ai_action_schema.py`, `test_ai_catalog.py`, `test_ai_prompt_builder.py`, `test_structured_generation.py`, `test_strict_ai_json.py`, `test_ai_proposal_validation.py`, `test_ai_argument_grounding.py`, `test_ai_authorization.py`, `test_ai_execution_bridge.py`, `test_ai_planner_security.py`, `test_ai_planner_integration.py`.
  - Supporting docs: `docs/ai_tool_calling_reference.md`, `docs/structured_action_schema.md`, `docs/model_execution_security.md`, plus updates to `AGENTS.md`, `README.md`, `docs/architecture.md`, `docs/configuration_reference.md`, `docs/tool_registry_reference.md`.

## 2. Real Host Verification Summary (Windows 11 x64 CPU, Qwen2.5-0.5B-Instruct Q4_K_M + llama.cpp b13171)
- **Structured Output Capability Probe (`scripts.inspect_planner --runtime-capabilities --json`)**:
  - `structured_generation_supported = true`, `supported_format = "response_format.json_schema (strict=True)"`, `schema_probe_passed = true` (`7/7` sub-probes passed, including length-truncation handling).
- **Controlled End-to-End Smoke Test (`scripts.planner_smoke_test --execute-real-action --json`)**:
  - `status = "PASSED"`: verified capability probe, deterministic bypass, live Qwen paraphrase (`"I need my calculator opened."` -> `apps.open(alias="calculator")`), clean safety handling for `"Awaaz thodi kam chahiye."` and `"cheez kholo"` (model returned `"answer"`), unknown-tool and malformed-JSON rejection, cancellation, confirmed real execution via `AIExecutionBridge` -> `ToolExecutor` (`apps.open(alias="notepad")` -> `spawned_pid: 9288`, `outcome = "UNVERIFIED"` / `LAUNCH_UNVERIFIED` honestly reflecting Windows 11 UWP Notepad stub handoff), and clean model cleanup.
- **12-Case Benchmark (`scripts.benchmark_planner --json --save-report`)**:
  - `candidate_selection_avg_ms = 8.019`, `prompt_build_avg_ms = 0.889`, `prompt_tokens_avg_estimated = 648.9`, `parse_validation_avg_ms = 0.499`, `cold_start_ms = 533.03`, `warm_inference_avg_ms = 1780.82`, `avg_completion_tokens = 28.8`, `peak_server_rss_mb = 574.82`.
  - Quality accuracy metrics reflect honest `Qwen2.5-0.5B` Q4 capability limits: `valid_json_rate_pct = 100.0`, `exact_tool_match_rate_pct = 42.9`, `exact_argument_match_rate_pct = 42.9`, `clarification_accuracy_pct = 0.0`, `invalid_proposal_rejection_rate_pct = 100.0` (0 unintended tool executions).
- **Quality Gate (`scripts.planner_quality_gate --full --json --save-report`)**:
  - `overall_status = "PART_5_3_PASS"` (`10/10` PASS, `pending_count = 0`, `failed_count = 0`, `phase_05_complete = false`).
