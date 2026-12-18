# JARVIS Lite — Filesystem Security Architecture (Phase 04, Parts 4.1–4.3)

## Core Security Invariants (Part 4.1 Read Discovery)

1. **Discovery Is Not Authorization**:
   - `jarvis_lite/tools/file_control/known_folders.py` resolves Windows `Desktop`, `Documents`, and `Downloads` via `SHGetKnownFolderPath` (`KF_FLAG_DONT_VERIFY = 0x00004000`) + `CoTaskMemFree` so missing folders are never silently created.
   - Discovered folders default to `approved = false` (`RootApprovalState.UNAPPROVED`) in `config/defaults.py` and `config/config.toml` until explicitly approved by the user.
2. **Strict Windows Path Validation (`path_validator.py`)**:
   - Rejects empty paths, inputs exceeding 1024 chars, control/null characters, UNC paths (`\\server\share`), device namespaces (`\\?\`, `\\.\`), drive-relative syntax (`C:foo.txt`), NTFS alternate data streams (`file.txt:stream`), `..` traversal, wildcards, trailing dots/spaces, and reserved DOS device names (`CON`, `NUL`, `COM1`, `LPT1`, etc.).
   - Enforces component-aware containment (`os.path.commonpath` + normalized path component comparison) so sibling prefix lookalikes (`Downloads_Outside`) cannot bypass `Downloads`.
3. **Reparse-Point, Symlink, Junction, & Cloud Guard (`reparse_guard.py`)**:
   - All filesystem stat checks use `os.lstat` or `os.DirEntry.stat(follow_symlinks=False)`.
   - Entries or ancestor segments carrying `S_ISLNK`, `FILE_ATTRIBUTE_REPARSE_POINT` (`0x0400`), or OneDrive/cloud recall flags (`FILE_ATTRIBUTE_OFFLINE`, `FILE_ATTRIBUTE_RECALL_ON_OPEN`, `FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS`, cloud tag `0x9000*`) are skipped by default (`allow_reparse_point_traversal = false`, `allow_cloud_placeholder_hydration = false`) so directory junctions cannot escape roots and cloud files are never downloaded during search.
4. **Protected Paths Exclusion (`protected_paths.py`)**:
   - Blocks OS directories (`C:\Windows`, `C:\Program Files`, `C:\Program Files (x86)`, `C:\ProgramData`), drive roots, raw `C:\Users` / `%USERPROFILE%`, `.ssh`, `.gnupg`, `.aws`, `.azure`, `.kube`, `.docker`, `.git`, `AppData` (outside OS temp isolation), browser profile stores (`Chrome/User Data`, `Edge/User Data`, `Firefox/Profiles`), and JARVIS-private internals (`config`, `data`, `logs`, `.venv`).
5. **Bounded Scanning & TOCTOU Awareness (`directory_scanner.py`, `verification.py`)**:
   - Hard caps enforced by `[files]` config validation: `default_max_depth=4`, `hard_max_depth=8`, `max_scanned_entries=10000`, `max_scanned_directories=1000`, `default_result_limit=20`, `max_result_limit=100`, `default_timeout_seconds=5`, `max_timeout_seconds=15`, `snapshot_ttl_seconds=300`.
   - Containment and `os.lstat` are rechecked immediately prior to metadata inspection; TOCTOU changes between snapshot capture and follow-up lookup raise `FILE_REFERENCE_STALE`.
6. **Configuration Tampering Rejection (`config/validator.py`)**:
   - Any attempt to set `require_explicit_root_approval = false`, `allow_reparse_point_traversal = true`, `allow_protected_directories = true`, `allow_cloud_placeholder_hydration = true`, `allow_remote_roots = true`, `allow_full_drive_scan = true`, or `include_full_paths_in_logs = true` fails config validation with `SECURITY_POLICY_VIOLATION`.

## Filesystem Mutation Guards (Part 4.2 Create & Rename)

7. **Strict Read/Write Separation (`write_guard.py`)**:
   - Approving a root for reading (`approved = true`) never authorizes creation or renaming.
   - Each root independently declares `allow_create_folder`, `allow_create_file`, `allow_rename_file`, and `allow_rename_folder` (all `false` by default). AI/workflow requests cannot elevate roots or bypass `[files.mutations]`.
8. **Single-Component Validation & Allowlisted Extensions (`filename_validator.py`)**:
   - Preserves valid English/Hindi/Unicode filenames verbatim while rejecting path separators, ADS colons, forbidden characters, trailing dots/spaces, and Windows DOS reserved names (`CON`, `NUL`, `COM1..9`, `LPT1..9`) with or without extensions.
   - Empty file creation defaults strictly to `.txt` / `.md` (with optional `.py`, `.js`, `.ts`, `.html`, `.css`, `.json`, `.java` only when `allow_source_file_creation = true`); active/executable/macro formats (`.exe`, `.bat`, `.ps1`, `.lnk`, `.docm`, etc.) and extensionless files are blocked.
9. **Atomic Exclusive / No-Replacement OS Primitives (`windows_backend.py`)**:
   - Directory creation uses `os.mkdir(dest)` without recursive parent auto-creation (`PARENT_DIRECTORY_NOT_FOUND` on missing parent).
   - Empty file creation uses `open(dest, "xb")` without truncation or overwrite.
   - Same-parent renames use Windows `kernel32.MoveFileExW(src, dst, 0)` with `dwFlags = 0` (omitting `MOVEFILE_REPLACE_EXISTING` and `MOVEFILE_COPY_ALLOWED`), rejecting any existing destination including case-insensitive equivalents and broken symlinks.
10. **Identity Revalidation, Hard Links, & Residual TOCTOU Boundaries**:
    - Parent and source `FileObjectIdentity` (`st_dev`, `st_ino`, `st_nlink`) are captured during read-only preflight, bound into `ToolConfirmationCoordinator` challenges for renames, and revalidated immediately before execution (`PARENT_IDENTITY_CHANGED` / `SOURCE_IDENTITY_CHANGED`).
    - Hard-linked files (`st_nlink > 1`) are flagged explicitly (`is_hard_linked = true`) without unlinking or modifying contents.
    - Residual limitation: Python/Win32 path-based calls cannot eliminate external OS race windows completely inside NTFS without kernel transactions; exclusive OS primitives prevent silent destination overwrite, and post-execution verification never performs automatic cleanup outside or inside roots (`max_mutation_retries = 0`).

## Safe Plain-Text Content Editing & Backup Guards (Part 4.3)

11. **Granular Content Permissions (`eligibility.py`)**:
    - Reading, initializing (`0`-byte only), appending, targeted editing, and full-content replacing require separate per-root boolean flags (`allow_content_read`, `allow_content_initialize`, `allow_content_append`, `allow_content_edit`, `allow_content_replace`), all defaulting to `false`.
12. **Sensitive, Binary, & NTFS Metadata Rejection (`eligibility.py`, `encoding.py`)**:
    - Refuses credential/key filenames (`.env`, `.pem`, `.key`, `credentials.json`), NUL-containing binaries, corrupt byte streams (`TEXT_ENCODING_UNSUPPORTED`), lone surrogates, hard-linked files (`nlink > 1`), `READONLY`, NTFS encrypted, and NTFS compressed files (`TEXT_METADATA_UNSUPPORTED`).
13. **Verified Pre-Edit Backups & Atomic Staging (`backup_manager.py`, `atomic_writer.py`)**:
    - Modifying existing non-empty files requires writing and SHA-256 verifying exact original bytes under `<project_root>/data/backups/text` (excluded from searchable roots, capped without auto-pruning).
    - Writes stage exclusively into a same-directory temp file (`O_CREAT | O_EXCL`), `os.fsync()`, SHA-256 readback, revalidate parent/source identity & live SHA-256 (`revalidate_expected_version`), and publish atomically (`os.replace` for edits, `MoveFileExW(0)` for `create_text`) with `allow_automatic_merge = false` and `allow_mutation_retry = false`.
14. **Strict Log Redaction (`editing_service.py`, `typing_service.py`)**:
    - `persist_contents_in_logs = false` is mandatory in config validation; file contents, replacement snippets, typed Unicode strings, and clipboard data are never emitted to logs.
15. **Document Opening vs PDF Extraction Separation (`document_control/eligibility.py`)**:
    - Document opening (`allow_document_open`) and PDF parsing (`allow_pdf_extract`) are independent opt-in per-root flags (`false` by default); `.py`/`.js`/`.html`/`.css`/`.json` require `[documents].allow_source_editor_opening = true` and refuse Windows OS associations.
16. **Verified Association & Shell-Free Launch (`associations.py`, `document_launcher.py`)**:
    - Rejects `.exe`/`.bat`/`.ps1`/`.vbs`/`.hta`/macro documents, blocks `cmd.exe`/`powershell.exe`/`python.exe` associations, and uses only `ShellExecuteExW(lpVerb="open")` or `subprocess.Popen(..., shell=False)`.
17. **Job-Object Isolated PDF Worker (`pdf/resource_limits.py`, `pdf/worker_manager.py`)**:
    - Attaches Win32 `WindowsJobObject` (`ActiveProcessLimit=1`, memory limit, `KILL_ON_JOB_CLOSE`) to single-process `sys._base_executable` workers before transmitting raw bytes or loading `pypdf`; rejects encrypted PDFs and logs zero extracted text (`log_document_contents = false`).
18. **Declarative Sequential Workflows (`workflow_control/`)**:
    - Compiles reviewed JSON definitions from `config/workflows/` into sequential tool steps dispatched exclusively via `ToolExecutor` under `TrustedInputSource.WORKFLOW`; prohibits arbitrary scripts, parallel execution, and nested workflows (`allow_generated_scripts = false`, `allow_parallel_execution = false`, `allow_nested_workflows = false`).
19. **Symbolic Future-Path Preflight (`workflow_control/preflight.py`)**:
    - Validates workflow target roots, single-component folder/file names, and projected nested paths before any mutating step starts, ensuring pre-existing collisions fail preflight cleanly without partial creation.
20. **No Automatic Deletion, Rollback, or Replay (`workflow_control/undo.py`, `executor.py`)**:
    - Keeps execution receipts session-local (`persist_execution_history = false`), never automatically deletes newly created files or folders on failure or cancellation, rejects replaying completed mutating steps during resume, and exposes eligible text-backup restores only via confirmed explicit undo actions.
