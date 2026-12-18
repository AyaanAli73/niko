# JARVIS Lite — File Tool Architecture (Phase 04, Part 4.1)

## Package Layout

- `jarvis_lite/tools/files.py` — Service facade (`FileToolService`) and blueprint convenience entry points (`find`, `list_roots`, `list_directory`, `find_latest`, `get_metadata`).
- `jarvis_lite/tools/file_control/`
  - `errors.py` — Stable Phase 04 Part 4.1 error code catalog (`FILES_ERROR_CODES`) and `FileControlError`.
  - `models.py` — Immutable dataclasses and enums (`ApprovedRoot`, `FileSearchRequest`, `FileSearchMatch`, `FileSearchSummary`, `FileSearchSnapshot`, `TerminationReason`, `MatchMode`, `SortOrder`).
  - `known_folders.py` — Win32 `SHGetKnownFolderPath` + `CoTaskMemFree` resolver with explicit `UNVERIFIED_FALLBACK` isolation.
  - `protected_paths.py` — OS, credential, browser-profile, and workspace-private exclusion policy.
  - `reparse_guard.py` — Non-following `os.lstat` / Win32 attribute inspection for symlinks, junctions, and cloud placeholders.
  - `path_validator.py` — Windows syntax checks, component containment, subpath/custom-root validation, and privacy redaction.
  - `root_registry.py` — Config approval evaluation + live disk state verification (`ApprovedRootRegistry`).
  - `file_types.py`, `filename_matcher.py`, `search_filters.py`, `result_sorting.py` — Extension groups, single-component Unicode matching, decimal/binary size & local timezone date filtering, and deterministic sorting.
  - `directory_scanner.py` — Bounded iterative `os.scandir` BFS traversal with cooperative cancellation and monotonic deadline checks.
  - `metadata.py`, `result_snapshot.py`, `verification.py` — Read-only `os.lstat` metadata extraction, session-scoped 300s snapshot storage (`FileSearchSnapshotStore`), and live stale/containment reverification.
  - `search_service.py`, `tool_handlers.py`, `file_search_parser.py` — End-to-end orchestration, canonical `ToolRegistry` adapters, and multilingual command parsing.

## Integration Points

- **Config (`[files]`, `[files.roots.*]`)**: Validated in `jarvis_lite/config/validator.py`, materialized into frozen `FilesConfig` / `FilesRootConfig` dataclasses.
- **Tools (`jarvis_lite/tools/catalog.py`)**: 7 canonical `files.*` tools under `ToolCategory.FILES` with granular permissions (`files.roots_inspect`, `files.search`, `files.directory_list`, `files.metadata_inspect`, `files.context_manage`).
- **Commands (`jarvis_lite/commands/parser.py`, `handlers/file_commands.py`)**: Scoped file parser runs prior to web search parser while preserving explicit Google/YouTube queries via web-provider disambiguation.
- **Health (`jarvis_lite/core/health.py`)**: Reports `file_search` component readiness separately from future Parts 4.2–4.5 (`file_workflows`).
