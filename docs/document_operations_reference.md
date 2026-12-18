# JARVIS Lite — Document Operations Reference (Phase 04, Part 4.4)

## 1. Overview
Phase 04, Part 4.4 adds safe document selection, registered/explicit viewer opening, filesystem metadata inspection, and session-local document context tracking strictly within approved local roots (`desktop`, `documents`, `downloads`).

## 2. Canonical Tool IDs (`ToolRegistry`)
`ToolRegistry` enforces `namespace.operation` single-dot identifiers:
- `documents.open` — Open an approved `.pdf`, `.txt`, `.md` (or `.py`/`.js`/`.html`/`.css`/`.json` when `[documents].allow_source_editor_opening = true` via explicit editor) using a verified handler or approved viewer.
- `documents.get_metadata` — Inspect OS file timestamps, size, and effective authorization capabilities without parsing PDF bodies.
- `documents.status` — Return current session document context, `pypdf` availability, Job Object control support, and configured limits.
- `documents.inspect_viewers` — Read-only discovery of installed Edge/Chrome/Firefox/Brave/Acrobat/Sumatra/Notepad/VS Code handlers and `.pdf`/`.txt` OS associations.
- `documents.clear_context` — Clear the temporary session-local document context.
- `documents.pdf_metadata` — Bounded offline PDF metadata, page count, and encryption status inspection (`documents.pdf.inspect` permission).
- `documents.pdf_page_count` — Bounded offline PDF page count check.
- `documents.pdf_extract_text` — Bounded 1-based page/range PDF text extraction.
- `documents.pdf_search` — Deterministic literal Unicode search across bounded PDF pages.

## 3. Target Selection Mechanisms
Each request accepts **strictly one** selection source:
1. Approved explicit path (`root` + `relative_path`, or unique filename within approved roots).
2. Active `files.find` snapshot reference (`index` + optional `snapshot_id`).
3. Session-local temporary `file_id` (`DocumentTarget.document_id`).
4. Temporary current document context (`document="current"`).

Mixed selectors (`DOCUMENT_AMBIGUOUS`), expired/modified snapshots (`DOCUMENT_REFERENCE_STALE`), or unapproved roots (`DOCUMENT_ACCESS_DENIED` / `DOCUMENT_OPEN_PERMISSION_DENIED`) fail without opening or guessing.

## 4. Verification Honesty (`DocumentOpenOutcome`)
- `DOCUMENT_OPEN_VERIFIED`: Process and visible window title matching the document were observed.
- `DOCUMENT_ACTIVATION_REQUESTED`: Windows `ShellExecuteExW(lpVerb="open")` or viewer launch succeeded, e.g. activating an existing browser tab where UI automation does not confirm tab identity (`document_identity_verified=False`). Existing viewer instances are never terminated on cleanup.
- `DOCUMENT_OPEN_FAILED` / `DOCUMENT_ASSOCIATION_UNVERIFIED` / `VIEWER_NOT_AVAILABLE`: Explicit failure without shell fallback.

## 5. Multilingual Command Examples
- **English**: `Open first PDF`, `Open first PDF in Chrome`, `Get PDF metadata`, `Show page count of this PDF`, `Read pages 1 to 3 of this PDF`, `Search for "budget" in this PDF`, `Stop PDF extraction`
- **Hinglish**: `Downloads mein Notes.txt Notepad mein kholo`, `Is PDF ke page 2 se text padho`, `Is PDF mein budget search karo`, `PDF reading rok do`
- **Hindi**: `डाउनलोड्स में से पहला पीडीएफ खोलो`, `इस पीडीएफ का पेज 2 पढ़ो`, `पीडीएफ पढ़ना रोक दो`
