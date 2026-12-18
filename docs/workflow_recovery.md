# JARVIS Lite — Failure Policies, Partial Completion & Safe Recovery (Phase 04, Part 4.5)

## 1. Honest Execution State Machine
`CREATED` -> `VALIDATING` -> `PREFLIGHT` -> (`AWAITING_CONFIRMATION`) -> `RUNNING` -> (`PAUSED_FOR_USER`) -> `COMPLETED` | `COMPLETED_WITH_WARNINGS` | `PARTIALLY_COMPLETED` | `FAILED` | `CANCELLED` | `TIMED_OUT` | `EXPIRED`.

## 2. Partial Completion & Mutation Replay Protection
- `automatic_mutation_retries` is strictly `0`: uncertain or failed filesystem mutations are never auto-retried.
- If earlier mutating steps succeed (e.g., folder created + `main.py` created + starter text verified) and a later step fails (e.g., VS Code launch fails), the run finishes as `PARTIALLY_COMPLETED`, preserves all created files untouched, skips downstream dependent steps, and lists exact completed side effects + manual recovery actions.

## 3. Narrow Continuation (`workflows.resume`)
- Permits resuming strictly `AWAITING_CONFIRMATION` (workflow plan confirmation) and `PAUSED_FOR_USER` (step-level confirmation pause) within `pending_run_ttl_seconds` (300s) for the exact same session and `definition_hash`.
- Refuses completed, failed, cancelled, or stale runs (`WORKFLOW_RESUME_UNSAFE` / `WORKFLOW_PLAN_STALE` / `WORKFLOW_RESUME_EXPIRED`) without replaying earlier mutating steps.

## 4. Non-Destructive Undo Eligibility (`undo.py`)
Desktop workflows do **not** fake ACID database rollback:
- **File & Folder Creation / Text Initialization**: Classified `MANUAL_RECOVERY_AVAILABLE` (`executable=false`); automatic file or recursive folder deletion is forbidden.
- **Verified Text Edits**: Reports backup references as `MANUAL_RECOVERY_AVAILABLE` without auto-restoration.
- **Verified Renames (`files.rename_file` / `rename_folder`)**: Classified `REVERSIBLE_WITH_VALIDATION` (`executable=true`) only if live `os.lstat` target identity matches `destination_identity_after`, original source name is unoccupied, and current rename permission holds; `workflows.execute_undo` executes one confirmed rename-back through `ToolExecutor` and issues a separate `UndoExecutionResult` receipt.
- **App / Document Opens**: Classified `NO_UNDO_REQUIRED` (existing user apps/tabs are never closed automatically).
