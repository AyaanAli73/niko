# Phase 04, Part 4.1 — Scoped File Search & Secure File Intelligence

- **Task ID**: `JARVIS-P04-001`
- **Status**: Implemented & Verified (Read-only bounded file search strictly within approved roots; Parts 4.2–4.5 file creation, renaming, editing, and document content operations remain deferred)
- **Runtime Baseline**: Python 3.14.4 x64 (`.venv\Scripts\python.exe`), zero new runtime dependencies.

## Key Deliverables

1. Windows Known Folder discovery (`Desktop`, `Documents`, `Downloads`) separated strictly from explicit configuration approval (`config/config.toml` keeps personal folders `approved = false` by default).
2. Centralized Windows path syntax, sibling-prefix containment, protected directory, symlink/junction, and OneDrive cloud-placeholder safety guards.
3. Bounded iterative `os.scandir` directory traversal respecting depth (`4` default / `8` hard max), scanned entries (`10,000`), scanned directories (`1,000`), result limit (`20` / `100`), timeout (`5s` / `15s`), and cooperative cancellation.
4. Multilingual EN/Hindi/Hinglish deterministic file command routing cleanly disambiguated from Google/YouTube web searches.
5. 7 canonical `ToolRegistry` tools (`files.list_roots`, `files.find`, `files.list_directory`, `files.get_metadata`, `files.find_latest`, `files.search_status`, `files.clear_search_context`).
6. Diagnostic & smoke tooling: `scripts/inspect_file_roots.py`, `scripts/inspect_file_tools.py`, `scripts/file_search_smoke_test.py`, `tests/fixtures/files/fixture_builder.py`, and `tests/smoke/test_windows_file_search_smoke.py`.

## Known Scope Boundaries

- Read-only metadata inspection only: file contents are never opened or read.
- OneDrive Files On-Demand cloud-only placeholders are skipped without hydration.
- File creation, folder creation, renaming, safe text editing, and PDF content extraction are intentionally left unimplemented until Phase 04 Parts 4.2–4.5.
