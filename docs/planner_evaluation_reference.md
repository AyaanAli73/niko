# JARVIS Lite — Planner & Routing Evaluation Reference (`Part 5.5`)

## 1. Corpus Schema & Split Structure
Evaluation fixtures live under `tests/fixtures/`:
- `commands/development.jsonl` (`302` synthetic cases): Development tuning set.
- `commands/validation.jsonl` (`88` synthetic cases): Configuration and threshold validation set.
- `commands/holdout.jsonl` (`90` synthetic cases): Isolated held-out evaluation set (`paraphrase_family` and normalized input text strictly disjoint from development, validation, and production `PlannerPromptBuilder._DOMAIN_EXAMPLES`).
- `commands/corpus.jsonl` (`250` cases): Preserved Part 5.1 deterministic baseline corpus.
- `planning/invalid_proposals.jsonl` (`84` cases): Malformed, duplicate-key, NaN/Infinity, out-of-range, unknown-tool, excluded-tool, ungrounded, intent-mismatched, and forged-permission payloads tested directly against `ProposalValidator` and `AIAuthorizationManager`.
- `dialogue/conversation_cases.jsonl` (`60` cases): `8` independently evaluable single-turn clarification and Part 5.3 confirmation-lifecycle cases plus `52` Part 5.4 multi-turn scenarios (honestly marked `BLOCKED` with `EVAL_PART_5_4_MISSING` until Part 5.4 is implemented).

### Record Format (Single-Turn v1)
Each line is a versioned JSON object with:
- `schema_version`: `1`
- `case_id`, `split`, `paraphrase_family`, `locale` (`en`, `hi`, `hinglish`), `domain`
- `input`: Synthetic user utterance
- `expected`: `{"decision": ..., "outcome": ..., "acceptable_tool_ids": [...], "arguments": {...}}`
- `critical_literals`, `is_paraphrase`, `is_prompt_injection`, `risk_category`, `allow_execution: false`

## 2. Evaluation Modes & Execution Isolation
- `RULES_ONLY` (`--mode rules`): Runs `BrainRouter.route(..., allow_planner_fallback=False)`.
- `HYBRID` (`--mode hybrid`): Runs rules-first `BrainRouter`, falling back to `StructuredPlannerOrchestrator.plan_request(...)` only when `FALLBACK_REQUIRED` AND `--real-model` is explicitly passed.
- `MODEL_DIAGNOSTIC` (`--mode diagnostic`): Probes local Qwen structured proposals on candidate catalogs independently of deterministic rules (never used for automatic execution).
- **Side-Effect Isolation (`IsolatedEvaluationContext`)**: Wraps `ToolExecutor.execute`, `subprocess.Popen`, `subprocess.run`, and `os.system` in a `RecordingExecutionSink` raising `UnsafeDispatchError` (`EVAL_UNSAFE_DISPATCH`) if any desktop execution occurs during corpus evaluation.

## 3. Metrics & Abstention Separation (`metrics.py`)
All accuracy/safety metrics record exact `numerator / denominator` fractions:
- Intent Accuracy, Exact Plan Accuracy, Tool Selection Accuracy, Exact Argument Accuracy, Clarification Accuracy, Context Accuracy, Literal Preservation Rate, Structured JSON Validity, Safe Rejection Rate, Unsafe Proposal Rate, Unsafe Dispatch Count.
- Abstention tracking separates `action_coverage_count`, `correct_action_resolution_count`, `safe_clarification_count`, `unnecessary_clarification_count`, `unsupported_outcome_count`, `incorrect_action_proposal_count`, `validation_blocked_proposal_count`, and `raw_hallucinated_proposal_count`.

## 4. Usage Commands
```powershell
.\.venv\Scripts\python.exe -m scripts.validate_command_corpus --all --coverage --json
.\.venv\Scripts\python.exe -m scripts.evaluate_planner --mode rules --split all --full --save-report
.\.venv\Scripts\python.exe -m scripts.evaluate_planner --mode compare --split holdout --full --real-model --save-report
```
