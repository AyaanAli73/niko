# JARVIS Lite — Workflow Engine Architecture (Phase 04, Part 4.5)

## 1. Execution Pipeline
`CommandParser` (`workflow_command_parser.py`) -> `WorkflowRegistry` -> Typed Parameter Validation (`parameters.py`) -> `WorkflowCompiler` -> Immutable `CompiledWorkflowPlan` -> `WorkflowPreflightService` -> Bound Confirmation (`WorkflowConfirmationChallenge`) -> Sequential `WorkflowEngine` -> `ToolExecutor.execute()` per step -> `WorkflowExecutionReceipt` -> Canonical `ActionResult`.

## 2. Key Architecture Guarantees
- **Declarative References (`references.py`)**: Uses strictly typed `{"$param": ...}`, `{"$output": {"step", "field"}}`, and `{"$template": ...}` objects validated against an allowlist (`ALLOWED_STEP_OUTPUT_FIELDS`). Zero `eval()`, `exec()`, or unrestricted template expressions.
- **Sequential Dependencies & Cycles (`schema.py`)**: Rejects missing dependencies, self-dependencies, forward references, cycles, and incompatible `$output` types cleanly before execution.
- **Symbolic Future-Path Preflight (`preflight.py`)**: When Step 1 creates a project folder and Step 2 creates `main.py` inside it, preflight validates the root, folder safety, existing collision check, and planned child filename symbolically without running `mkdir` prematurely, then re-binds verified actual `relative_path` output before Step 2 executes.
- **Lock Ownership (`executor.py`)**: `ToolExecutor` recognizes `manages_own_orchestration_lock=True` on workflow orchestrator tools (`workflows.run`, `resume`, `execute_undo`) so `WorkflowEngine._exec_lock` enforces 1 concurrent workflow while individual inner step tools acquire `ToolExecutor._op_lock` normally with zero deadlocks.
- **Shared Deadlines & Cancellation**: Monotonic deadlines apply across the entire run (`max_timeout_seconds = 120`), and `ToolExecutor.cancel_active_operation()` triggers registered workflow cancellation hooks both mid-step and cleanly between steps.
