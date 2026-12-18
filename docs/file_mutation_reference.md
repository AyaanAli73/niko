# JARVIS Lite — File & Folder Creation and Renaming Reference (Phase 04, Part 4.2)

## Overview

Phase 04 Part 4.2 adds scoped, collision-safe, non-overwriting filesystem creation and same-parent renaming strictly inside explicitly write-authorized approved directories.

- **Supported Operations**:
  - `files.create_folder` — Exclusive directory creation (`os.mkdir`, no recursive parent creation).
  - `files.create_file` — Exclusive empty file creation (`open(dest, "xb")`, `.txt` / `.md` by default; optional source extensions `.py`, `.js`, `.ts`, `.html`, `.css`, `.json`, `.java` only when `[files.mutations].allow_source_file_creation = true`).
  - `files.rename_file` — Same-parent file renaming via `kernel32.MoveFileExW(..., dwFlags=0)` with confirmation binding and `FILE_REFERENCE_STALE` snapshot checks.
  - `files.rename_folder` — Same-parent folder renaming via `MoveFileExW(..., 0)` with bounded child safety checks, nested-root protection, and confirmation binding.
  - Read-only inspection tools: `files.inspect_mutation`, `files.last_mutation`, `files.mutation_capabilities`.
- **Prohibited Operations**: Deletion, Recycle Bin moves, copying, cross-directory/cross-volume moving, overwriting/truncating existing files, merging existing directories, bulk renaming, executable creation (`.exe`, `.bat`, `.ps1`, `.lnk`, etc.), and automatic undo.

## Granular Write Permissions

Read approval (`[files.roots.<id>].approved = true`) **does not** grant write permission. Each root requires explicit per-operation authorization in configuration:

```toml
[files.roots.desktop]
approved = true
allow_create_folder = true
allow_create_file = true
allow_rename_file = true
allow_rename_folder = true
```

## Confirmation & Dry-Run

- `require_rename_confirmation = true` and `require_nonempty_folder_confirmation = true` enforce single-use `ToolConfirmationCoordinator` tokens bound to session ID, tool ID, normalized arguments, and live parent/source object identities (`st_dev:st_ino`).
- Add `--dry-run` to any typed command (or `dry_run=True` on `ToolRequest`) to execute read-only preflight validation without modifying disk state.

## Supported Multilingual Commands (EN / Hindi / Hinglish)

- Folder Creation: `create folder Python Projects on Desktop`, `Desktop par Python Projects folder banao`, `डेस्कटॉप पर नया प्रोजेक्ट नाम का फोल्डर बनाओ`
- File Creation: `create notes.txt in Downloads`, `create a text file named Notes in Documents`, `Downloads mein notes.txt file banao`, `डाउनलोड्स में नोट्स नाम की टेक्स्ट फाइल बनाओ`
- File Renaming: `rename report.txt to project.txt in Documents`, `rename file 2 to notes.txt`, `second file ka naam notes.txt kar do`, `दूसरी फाइल का नाम project.txt कर दो`
- Folder Renaming: `rename folder Old Project to New Project on Desktop`, `Old Project folder ka naam New Project karo`, `पुराने प्रोजेक्ट फोल्डर का नाम नया प्रोजेक्ट करो`
- Confirmation & Inspection: `confirm file rename`, `show last file operation`, `check folder creation --dry-run`

## Stable Error Codes

- `FILE_WRITE_DISABLED`, `FILE_WRITE_PERMISSION_DENIED`
- `INVALID_FILENAME`, `RESERVED_FILENAME`, `UNSUPPORTED_FILE_EXTENSION`, `EXTENSION_CHANGE_NOT_ALLOWED`
- `PARENT_DIRECTORY_NOT_FOUND`, `PARENT_IDENTITY_CHANGED`, `SOURCE_NOT_FOUND`, `SOURCE_IDENTITY_CHANGED`, `SOURCE_TYPE_MISMATCH`, `FILE_REFERENCE_STALE`
- `DESTINATION_ALREADY_EXISTS`, `DESTINATION_COLLISION`, `CASE_ONLY_RENAME_UNSUPPORTED`, `NONEMPTY_FOLDER_UNSUPPORTED`
- `ROOT_MUTATION_FORBIDDEN`, `CROSS_DIRECTORY_MOVE_UNSUPPORTED`, `REPARSE_POINT_REJECTED`, `PROTECTED_PATH`, `PATH_OUTSIDE_APPROVED_ROOT`
- `FILE_SHARING_VIOLATION`, `FILESYSTEM_READ_ONLY`, `STORAGE_INSUFFICIENT`
- `CONFIRMATION_REQUIRED`, `CONFIRMATION_INVALID`, `CONFIRMATION_EXPIRED`, `CANCELLED`, `MUTATION_UNVERIFIED`, `MUTATION_AMBIGUOUS`, `MUTATION_TIMEOUT`
