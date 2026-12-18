# JARVIS Lite — File Mutation Architecture (Phase 04, Part 4.2)

## Execution Pipeline

1. **Command Parsing & Normalization**: `file_mutation_parser.py` translates EN/Hindi/Hinglish instructions into structured `ToolRequest` calls while guarding unquoted negations (`mat banao`, `rename mat karo`), preserving quoted filenames (`"Do not delete.txt"`), and rejecting multi-action compound instructions.
2. **ToolExecutor Boundary**: Enforces schema validation, `[files.mutations].enabled`, granular `files.*` permissions, and monotonic deadlines under serialization lock (`_op_lock`).
3. **Write Authorization (`write_guard.py`)**: Checks `[files].enabled`, `[files.mutations].enabled`, per-operation toggles, `RootApprovalState.APPROVED`, local storage, and explicit root write flags (`allow_create_folder`, `allow_create_file`, `allow_rename_file`, `allow_rename_folder`).
4. **Validation & Resolution (`filename_validator.py`, `destination_resolver.py`, `collision_detector.py`)**: Validates single-component Unicode names, verifies parent existence (`PARENT_DIRECTORY_NOT_FOUND`), blocks reparse/protected/outside-root destinations, captures `FileObjectIdentity` (`st_dev`, `st_ino`, `st_nlink`), and checks exact + case-insensitive collisions + broken symlinks.
5. **Read-Only Preflight & Confirmation (`preflight.py`, `ToolConfirmationCoordinator`)**: Returns `MutationPreflightResult`. For file/folder renames, issues a single-use token bound to exact arguments and live `src`/`parent` identities.
6. **Pre-Mutation Revalidation & OS Execution (`folder_creator.py`, `file_creator.py`, `rename_service.py`, `windows_backend.py`)**:
   - Re-checks `FileObjectIdentity`, collisions, deadline, and cancellation immediately before execution.
   - Folder creation uses `os.mkdir(dest)` (exclusive).
   - File creation uses `open(dest, "xb")` (exclusive empty creation).
   - Renaming uses Windows `kernel32.MoveFileExW(src, dst, 0)` (`dwFlags = 0`: no replacement, no cross-volume copy).
   - Retries remain strictly prohibited (`max_mutation_retries = 0`).
7. **Post-Operation Readback, Snapshots, & Receipts (`verification.py`, `result_snapshot.py`, `mutation_receipt.py`)**:
   - Re-inspects destination via non-following `os.lstat` (`FOLDER_CREATED_VERIFIED`, `FILE_CREATED_VERIFIED`, `FILE_RENAMED_VERIFIED`, `FOLDER_RENAMED_VERIFIED`, or `MUTATION_SUBMITTED_UNVERIFIED` / `PARTIAL_EXECUTION`).
   - Invalidates affected `FileSearchSnapshotStore` entries and renamed folder descendant paths.
   - Records session-local `MutationReceipt` objects (capped at `receipt_limit = 20`) carrying future-undo evidence without enabling automatic deletion or automatic undo.
