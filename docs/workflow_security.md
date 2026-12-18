# JARVIS Lite — Workflow Security Boundaries (Phase 04, Part 4.5)

## 1. Trusted Definition & Template Governance
- **Trusted Sources (`loader.py`)**: Built-in definitions load strictly from `config/workflows/*.json`; optional custom definitions stay disabled (`custom_workflows_enabled = false`) and refuse `downloads`, `temp`, `..`, or arbitrary filesystem paths.
- **Strict JSON Schema (`schema.py`)**: Rejects duplicate JSON keys, unknown keys, unsupported `schema_version`, oversized files (`> 65536` bytes), script/override fields (`bypass_permissions`, `force_execution`, `allow_all_tools`, `script`, `command`), code expressions, and nested `workflows.*` calls.
- **Static Templates (`templates.py`)**: Loaded solely from allowlisted UTF-8 `.txt` data files under `assets/templates/`, never imported/executed or formatted with arbitrary user input.

## 2. Config Security Invariants (`config/validator.py`)
Permanently refuses disabling or weakening:
- `require_full_preflight = true`
- `require_mutation_plan_confirmation = true`
- `verify_required_steps = true`
- `automatic_mutation_retries = 0`
- `allow_nested_workflows = false`
- `allow_parallel_execution = false`
- `allow_generated_scripts = false`
- `allow_automatic_rollback = false`
- `allow_automatic_deletion = false`
- `persist_execution_history = false`

## 3. Execution & Privilege Isolation
- Inner step `ExecutionContext` always carries `TrustedInputSource.WORKFLOW` (`permissions.py` forces confirmation on `DISRUPTIVE` operations and maintains every per-root and per-tool permission gate).
- Confirmation challenges (`wfconf_*`) bind strictly to `(session_id, workflow_id, workflow_version, plan_hash, parameter_hash, ttl)` and fail with `WORKFLOW_PLAN_STALE` if definitions or parameters change after preview.
- Workflow logs (`jarvis_lite.workflows`) record run/step IDs, tool IDs, outcomes, and timings only — omitting private project names, full absolute paths, and template/source contents.
