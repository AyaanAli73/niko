# Phase 09, Part 9.2 — Intelligent Multi-Step AI Planning & Sequential Workflow Execution

## Overview
Part 9.2 extends the Part 9.1 `AgentController` state machine (`jarvis_lite/agent/`) with bounded, validated, sequential multi-step planning and workflow execution.

## Implemented Components
- **Strict Plan Schema & Parser** (`jarvis_lite/agent/plan_schema.py`): Typed `PlanOutputType`, `PlanStep`, `PlanProposal`, `ValidatedPlan`, `ResultReference`, `StepExecutionResult`, `WorkflowExecutionResult`, and strict stdlib `parse_plan_json` (rejects prose, duplicate keys, `NaN`/`Infinity`, excessive nesting, unknown keys, and forged privilege/budget overrides).
- **25-Point PlanValidator** (`jarvis_lite/agent/plan_validator.py`): Validates step count (`<= 8`), unique step IDs, registered tools, required/typed arguments, DAG sequential dependency order, `$ref:<step_id>.<field>` allowlists, risk/confirmation requirements, and SHA-256 plan digests.
- **Ephemeral Result References** (`jarvis_lite/agent/references.py`): `EphemeralWorkflowResultStore` bound to `(job_id, plan_id)`, enforcing verified source steps, explicit dependency edges, and allowlisted scalar fields only.
- **Time Budgets & Controlled Retry** (`jarvis_lite/agent/budgets.py`, `jarvis_lite/agent/retry_policy.py`): Monotonic budgets (`30s` planning, `60s` execution, `15s` step, `180s` job lifetime) and read-only-only bounded retry (`max_retries_per_step=1`, `max_total_retries=2`, never retrying mutations or uncertain side effects).
- **Rules-First & Local Qwen Planner** (`jarvis_lite/agent/planner.py`): Complexity classifier, deterministic compound planner (preserving quoted literals and English/Hindi/Hinglish multi-step phrases), and `LocalQwenPlannerAdapter` reusing `LocalModelService` with at most 1 bounded repair attempt.
- **Sequential WorkflowExecutor** (`jarvis_lite/agent/workflow.py`): Executes validated steps one-by-one under a single `AgentJob`, enforcing `DesktopInputOwnershipService`, fail-fast dependency skipping, cancellation, and honest `PARTIAL_SUCCESS` reporting.
- **CLIs & Diagnostics**: `scripts/preview_workflow_plan.py`, `scripts/workflow_smoke_test.py`, `scripts/benchmark_workflow.py`, `agent_workflow_planner` in `jarvis_lite/core/health.py`, and `handle_agent_plan_preview` in `jarvis_lite/commands/handlers/agent_commands.py`.
