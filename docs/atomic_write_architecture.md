# JARVIS Lite — Atomic Write & Backup Architecture (Phase 04, Part 4.3)

## 1. Two-Stage Atomic Write Pipeline (`atomic_writer.py`)
Every modifying plain-text operation follows a deterministic sequence with `max_mutation_retries = 0`:
1. **Authorization & Target Validation (`eligibility.py`)**: Verify root permission, local filesystem containment, protected-path exclusion, extension allowlist, non-following `os.lstat` reparse/cloud safety, hard-link (`nlink == 1`), and writable NTFS metadata flags.
2. **Bounded Read & Deterministic Version (`text_reader.py`, `content_version.py`)**: Read bytes up to `max_edit_bytes`, decode strictly, compute SHA-256 + NTFS identity fingerprint (`version_id`, `device_id`, `file_index`, `modified_ns`). Reject any stale/mismatched `expected_version_id` with `TEXT_CONTENT_CONFLICT` / `TEXT_CONTENT_VERSION_STALE`.
3. **Edit Plan & Diff Preview (`edit_planner.py`, `edit_preview.py`)**: Compute exact `resulting_bytes` and bounded `difflib.unified_diff`. Short-circuit identically matching targets as `NO_CONTENT_CHANGE` with zero backup/disk writes.
4. **Bound Confirmation (`editing_service.py`)**: For `replace_content` and multi-match `replace_text(..., occurrence="all")`, issue a `ToolConfirmationCoordinator` challenge bound to `(session_id, tool_id, root, relative_path, src_sha256, dst_sha256)`.
5. **Verified Backup (`backup_manager.py`)**: When modifying non-empty files (`require_verified_backup = true`), write exact original bytes to `<project_root>/data/backups/text/`, `fsync`, re-read and verify byte-exact SHA-256 before continuing. Respect `max_single_backup_bytes` (`1 MiB`), `max_backup_count` (`20`), and `max_total_bytes` (`32 MiB`) with `automatic_pruning = false`. Any backup error aborts the edit.
6. **Same-Directory Exclusive Temp Staging (`stage_temp_file_exclusively`)**: Create `<parent>/.jarvis_tmp_<token>` using `O_CREAT | O_EXCL | O_RDWR`, write `resulting_bytes`, `flush()`, and `os.fsync()`.
7. **Staged Hash Readback (`verify_staged_file`)**: Re-read staged temp file bytes and assert exact SHA-256 match (`STAGED_CONTENT_VERIFICATION_FAILED`).
8. **Pre-Commit Revalidation (`revalidate_expected_version`)**: Re-inspect live parent/source identity and live file SHA-256 right before publication; abort on external modification (`TEXT_CONTENT_CONFLICT`).
9. **Atomic Publish (`publish_staged_file`)**:
   - `files.create_text`: Win32 `MoveFileExW(temp, target, 0)` (no overwrite; refuses collisions).
   - Existing file edits (`initialize_text`, `append_text`, `replace_text`, `replace_content`): `os.replace(temp, target)` within the same directory.
   - Temporary files are always cleaned up on pre-commit abort.
10. **Post-Commit Readback & Snapshot Invalidation (`verification.py`)**: Re-read target bytes with `os.lstat`, verify SHA-256 (`TEXT_EDIT_VERIFIED`), invalidate `FileSearchSnapshot`, and record session-local `TextEditReceipt`.

## 2. Residual NTFS Concurrency Boundary
Without Windows TxF kernel transactions, user-space `revalidate_expected_version` + `os.replace` narrows external race windows to microseconds and prevents torn half-written files or silent `create_text` overwrites, backed by the pre-commit SHA-256 backup copy.
