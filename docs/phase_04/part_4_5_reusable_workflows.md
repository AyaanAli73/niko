# Phase 04, Part 4.5 — Reusable Macros & Declarative Desktop Workflows

## 1. Objective
Implement a declarative, schema-validated sequential workflow engine combining existing `ToolRegistry` tools into named practical desktop workflows (`coding_workspace`, `python_project_setup`, `web_project_setup`, `study_workspace`, `open_selected_pdf`) with preflight checks, bound confirmations, partial completion receipts, emergency cancellation, and safe undo eligibility.

## 2. Implemented Deliverables
- **Core Engine (`jarvis_lite/tools/workflow_control/` & `jarvis_lite/tools/workflows.py`)**:
  - `models.py`, `errors.py`, `templates.py`, `parameters.py`, `references.py`, `schema.py`, `loader.py`, `registry.py`, `compiler.py`, `preflight.py`, `undo.py`, `executor.py`, `tool_handlers.py`, `workflow_command_parser.py`
- **Trusted Configuration, Templates, & Definitions**:
  - `assets/templates/python/main.py.txt`, `assets/templates/web/{index.html,style.css,script.js}.txt`
  - `config/workflows/{coding_workspace,python_project_setup,web_project_setup,study_workspace,open_selected_pdf}.json`
  - `[workflows]` configuration in `config/config.toml`, `schema.py`, `defaults.py`, `loader.py`, `validator.py`
- **Tooling, Commands, Health, Scripts & Tests**:
  - Registered `9` canonical `workflows.*` tools (`ToolRegistry` total = `145`), EN/HI/Hinglish routing (`workflow_commands.py`, `commands/parser.py`), `doctor` check (`file_workflows`), `scripts/inspect_workflows.py`, `scripts/workflow_smoke_test.py`, `scripts/file_workflow_quality_gate.py`, `scripts/run_file_workflow_checks.ps1`, `13` non-smoke workflow test files + `tests/smoke/test_windows_workflow_smoke.py`.

## 3. Environment & Honesty Notes
- **Runtime**: Python `3.14.4` x64 with zero new runtime dependencies installed (zero heavyweight agent frameworks).
- **VS Code Discovery on Host**: Live host discovery reports Visual Studio Code (`vscode`) as `NOT_INSTALLED` (`notepad`, `google_chrome`, `microsoft_edge` are `AVAILABLE`). Both `doctor` and `inspect_workflows` surface this accurately, and VS Code launch + source editing flows were exercised cleanly via `StubAppToolService` in controlled sandboxes while live missing-app preflight (`NOT_INSTALLED` before Step 1) was verified natively.
