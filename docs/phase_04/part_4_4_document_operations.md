# Phase 04, Part 4.4 — Secure Document Operations & Offline PDF Extraction

## 1. Objective
Implement verified Windows document opening, approved handler/viewer inspection, basic OS document metadata, session-scoped document context tracking, and isolated, Win32 Job-Object-bounded offline PDF inspection, text extraction, and search.

## 2. Implemented Components
- **Package (`jarvis_lite/tools/document_control/`)**:
  - `models.py`, `errors.py`, `document_types.py`, `eligibility.py`, `document_context.py`, `target_resolver.py`, `metadata.py`, `associations.py`, `viewer_registry.py`, `document_launcher.py`, `verification.py`, `tool_handlers.py`, `document_command_parser.py`
- **Isolated PDF Worker (`jarvis_lite/tools/document_control/pdf/`)**:
  - `dependency.py`, `resource_limits.py`, `reader.py`, `page_ranges.py`, `metadata.py`, `extraction.py`, `text_search.py`, `worker.py`, `worker_manager.py`
- **Facade, Tools, Commands, Health, & Fixtures**:
  - `jarvis_lite/tools/documents.py`, `jarvis_lite/commands/handlers/document_commands.py`, `ToolRegistry` (`9` `documents.*` tools), `core/health.py` (`document_operations`, `pdf_extraction`)
  - `requirements/documents.txt` (optional `pypdf==7.3.1`), `tests/fixtures/documents/` (`6` static `.pdf` binary fixtures + `fixture_builder.py`), `scripts/` CLIs (`inspect_document_tools.py`, `document_smoke_test.py`, `pdf_extraction_smoke_test.py`, `document_operations_quality_gate.py`)

## 3. Environment & Verification Notes
- **Python 3.14.4 Dependency Decision**: Optional `pypdf==7.3.1` wheel compatibility was verified via `pip install --dry-run` (pure-Python wheel, `Requires-Python >= 3.10`), then installation was deliberately skipped by user choice; `[documents.pdf].extraction_enabled` remains `false` by default in `config/config.toml`.
- **Native Windows Verification**:
  - `shlwapi.AssocQueryStringW` + `winreg` verified `.pdf` (`msedge.exe`) and `.txt` (`Notepad.exe`) handlers safely on Windows 11 x64 (`doctor` -> `document_operations=HEALTHY`, `pdf_extraction=DISABLED`).
  - Win32 `WindowsJobObject` (`ActiveProcessLimit=1`, memory limit, `KILL_ON_JOB_CLOSE`) was natively verified against single-process `sys._base_executable` worker subprocesses.
- **Test Boundaries**: Viewer GUI launching (`ShellExecuteExW` / `Popen`) and `pypdf` parsing internals are mocked/stubbed in non-smoke `pytest` suites; controlled read-only smoke checks run via `pytest -m smoke` (`run_live=False`).
