# Phase 04 — Part 4.3: Safe Text File Editing, Atomic Writes, Backups, and Unicode GUI Typing

- **Task ID**: JARVIS-P04-003
- **Runtime Baseline**: Python 3.14.4 x64 (`.venv\Scripts\python.exe`), zero new dependencies.
- **Status**: Implemented & verified via unit, security, integration, CLI, sandbox smoke, and quality-gate tests.

## Implemented Components
- **Text Editing Core (`jarvis_lite/tools/file_control/editing/`)**:
  - `models.py`, `errors.py`
  - `eligibility.py` (separate per-root content permissions, sensitive/hard-link/NTFS/reparse guards)
  - `encoding.py`, `newline_policy.py` (strict UTF-8/UTF-8 BOM/UTF-16 LE/BE decoding + `CRLF`/`LF` preservation)
  - `content_version.py` (deterministic SHA-256 + NTFS object identity fingerprinting & stale/conflict detection)
  - `text_reader.py`, `edit_preview.py`, `edit_planner.py`, `edit_receipts.py`
  - `backup_manager.py` (verified byte-exact backups in `<project_root>/data/backups/text`, capped without auto-pruning)
  - `atomic_writer.py`, `verification.py`, `editing_service.py`
  - `text_command_parser.py` (multilingual EN/HI/Hinglish text + GUI Unicode typing parser)
- **GUI Unicode Typing & Clipboard Guard (`jarvis_lite/tools/text_control/`)**:
  - `models.py`, `target_guard.py` (`GetGUIThreadInfo`, `ES_PASSWORD`, `EM_GETSEL`, VS Code non-editor & terminal blocks)
  - `unicode_insertion.py` + `input_control/unicode_input.py` (`chunk_utf16_units_safely`, literal multiline `VK_RETURN`, focus-loss abort)
  - `clipboard_adapter.py`, `clipboard_transaction.py` (`CF_UNICODETEXT` transaction + sequence-conflict detection)
  - `verification.py`, `typing_service.py`
- **Service Facade, ToolRegistry, Configuration, & Health**:
  - `jarvis_lite/tools/text.py` (`TextToolService`)
  - 10 canonical tools in `jarvis_lite/tools/catalog.py` & `jarvis_lite/tools/file_control/tool_handlers.py`
  - Config schema/defaults/loader/validator (`[files.roots.*]` content flags, `[files.text]`, `[files.text.backups]`, `[text_gui]`)
  - Command handlers (`jarvis_lite/commands/handlers/text_commands.py`), `doctor` health checks (`jarvis_lite/core/health.py`)

## Separation From Future Parts
- PDF/Word/spreadsheet/binary document extraction & structured editing belong to **Part 4.4** (not implemented).
- Multi-step reusable workflows belong to **Part 4.5** (not implemented).
