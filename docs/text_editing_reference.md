# JARVIS Lite — Safe Text File Editing Reference (Phase 04, Part 4.3)

## 1. Overview
Part 4.3 extends approved-root filesystem capabilities with bounded plain-text reading, exclusive content creation, empty-file initialization, atomic append, disambiguated snippet replacement, and confirmed full-content replacement—strictly separated from GUI text typing (`text.type`).

## 2. Granular Per-Root Content Permissions
Each root in `[files.roots.<id>]` independently declares boolean content flags (all `false` by default):
- `allow_content_read` -> authorizes `files.read_text` and `files.preview_edit`
- `allow_content_initialize` -> authorizes `files.initialize_text` (and combines with `allow_create_file` for `files.create_text`)
- `allow_content_append` -> authorizes `files.append_text`
- `allow_content_edit` -> authorizes `files.replace_text`
- `allow_content_replace` -> authorizes confirmed `files.replace_content`

Read approval (`approved = true`, `allow_content_read = true`) never grants content write permissions.

## 3. Eligible Files & Hard Boundaries
- Default plain-text extensions: `.txt`, `.md` (`[files.mutations].allowed_text_extensions`).
- Optional source extensions (`.py`, `.js`, `.ts`, `.html`, `.css`, `.json`, `.java`): allowed **only** when `[files.text].allow_source_file_editing = true`.
- Blocked unconditionally: secrets (`.env`, `.pem`, `.key`, `credentials.json`, etc.), binaries / NUL-containing payloads, symlinks/junctions/cloud placeholders (`REPARSE_POINT_REJECTED`), hard-linked files (`nlink > 1`), `READONLY`, NTFS encrypted, and NTFS compressed files (`TEXT_METADATA_UNSUPPORTED`), plus protected system/JARVIS directories (`PROTECTED_PATH`).
- Hard byte bounds: `max_read_bytes = 1 MiB`, `max_edit_bytes = 1 MiB`, `max_result_bytes = 2 MiB`, `max_payload_bytes = 64 KiB`.
- Strict decoding/encoding: UTF-8, UTF-8 BOM (`utf-8-sig`), UTF-16 LE BOM, UTF-16 BE BOM; malformed byte streams fail with `TEXT_ENCODING_UNSUPPORTED` without silent character replacement.
- Line endings (`CRLF` / `LF` / `CR` / `MIXED` / `NONE`) are detected from existing content and preserved for inserted fragments.

## 4. Operations Summary
- **`files.read_text`**: Bounded UTF-8/UTF-16 read returning `TextReadResult` and deterministic SHA-256 + object-identity `TextContentVersion`.
- **`files.create_text`**: Exclusive creation with content using `MoveFileExW(0)`; fails with `DESTINATION_ALREADY_EXISTS` on collision.
- **`files.initialize_text`**: Writes strictly to existing `0`-byte files; refuses non-empty files with `FILE_NOT_EMPTY`.
- **`files.append_text`**: Appends literal text after creating a verified byte-exact backup (for non-empty targets).
- **`files.replace_text`**: Exact literal substring replacement supporting `unspecified`, `first`, `specific_index`, and `all` (`TEXT_MATCH_AMBIGUOUS` when >1 match is unspecified; bound confirmation required when `all` matches >1 occurrences).
- **`files.replace_content`**: Full replacement requiring explicit bound confirmation and verified backup (`files.replace_confirm`).
- **`files.preview_edit` / `files.last_edit`**: Bounded unified-diff preview (no backups/writes) and session-local `TextEditReceipt` audit history.
