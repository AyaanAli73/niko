# Phase 04, Part 4.2 — Safe File & Folder Creation and Renaming

- **Task ID**: `JARVIS-P04-002`
- **Status**: Implemented & Verified against isolated Windows fixtures (parts 4.3–4.5 text editing, PDF operations, and multi-step workflows remain deferred)
- **Runtime Baseline**: Python 3.14.4 x64 (`.venv\Scripts\python.exe`), zero new runtime dependencies.

## Key Deliverables

1. Granular read/write authorization (`[files.roots.*]` `allow_create_folder`, `allow_create_file`, `allow_rename_file`, `allow_rename_folder`, all `false` by default) and `[files.mutations]` policy validation.
2. Single-component Unicode filename validation (`mutations/filename_validator.py`) rejecting Windows reserved device names, ADS colons, separators, trailing dots/spaces, and executable/active extensions.
3. Read-only mutation preflight (`mutations/preflight.py`), parent/source `FileObjectIdentity` (`st_dev`, `st_ino`, `st_nlink`) capture & revalidation, and `CollisionDetector` catching exact, case-insensitive, broken-symlink, and junction collisions.
4. Exclusive OS primitives (`os.mkdir`, `open(..., "xb")`, Windows `kernel32.MoveFileExW(..., 0)`) with `max_mutation_retries = 0`, `ToolConfirmationCoordinator` token binding for renames, snapshot invalidation (`FileSearchSnapshotStore`), and session-local `MutationReceipt` storage.
5. Seven new canonical `ToolRegistry` tools (`files.create_folder`, `files.create_file`, `files.rename_file`, `files.rename_folder`, `files.inspect_mutation`, `files.last_mutation`, `files.mutation_capabilities`) plus multilingual EN/Hindi/Hinglish routing and negation/compound protection.
6. Diagnostic, smoke, and quality gate CLIs: `scripts/inspect_file_mutations.py`, `scripts/file_mutation_smoke_test.py`, `scripts/file_mutation_quality_gate.py`, and 12 automated test suites.

## Known Limitations

- File/folder deletion, Recycle Bin integration, file copying, cross-directory/cross-volume moving, overwriting, content writing, PDF extraction, and automatic undo remain disabled/unimplemented until Parts 4.3–4.5.
- Case-only renaming (`notes.txt` -> `Notes.txt`) is conservatively disabled (`allow_case_only_rename = false` -> `CASE_ONLY_RENAME_UNSUPPORTED`).
- Residual TOCTOU window exists between preflight and OS execution outside atomic OS creation/no-replace calls.
