# JARVIS Lite — Scoped File Search Reference (Phase 04, Part 4.1)

## Overview

Phase 04 Part 4.1 introduces read-only, bounded filesystem discovery and metadata inspection strictly inside user-approved directories (`Desktop`, `Documents`, `Downloads`, and explicitly approved custom local paths). No filesystem writes, deletions, renames, or file-content reads are performed in Part 4.1.

## Public Python & Tool Interface

- **Public Service Facade**: `jarvis_lite/tools/files.py` (`FileToolService`, plus `files.find(root="Downloads", extension=".pdf")`, `list_roots`, `list_directory`, `find_latest`, `get_metadata`)
- **Registered Canonical Tools (`ToolRegistry`)**:
  1. `files.list_roots` — Inspect discovered Windows Known Folders and explicit approval state (`files.roots_inspect`).
  2. `files.find` — Scoped bounded search across approved roots with filename, extension, semantic `file_type`, size, date window, depth, sort, and timeout filters (`files.search`).
  3. `files.list_directory` — Depth-0 immediate directory listing inside an approved root or subpath (`files.directory_list`).
  4. `files.get_metadata` — Verify live filesystem metadata (size, UTC timestamps, attributes) by 1-based snapshot index or approved path without reading file bytes (`files.metadata_inspect`).
  5. `files.find_latest` — Most recently modified files ordered by observed `st_mtime` (`files.search`).
  6. `files.search_status` — Inspect approved roots count and active session snapshot summary (`files.roots_inspect`).
  7. `files.clear_search_context` — Clear in-memory session file search snapshots (`files.context_manage`).

## Supported Multilingual Commands (EN / Hindi / Hinglish)

- Root discovery: `list approved folders`, `show approved folders`, `which folders can you search`, `kaunse folders approved hain`
- Search:
  - `Find report.pdf in Downloads`
  - `Find PDF files in Downloads`
  - `search Python files on Desktop`
  - `Downloads mein PDF dhundo`
  - `Desktop par photos dikhao`
  - `Documents mein aaj ki files dikhao`
  - `डाउनलोड्स में पीडीएफ ढूंढो`
- Size & Date Filters:
  - `Find files larger than 10 MB in Downloads`
  - `Find files modified today in Documents`
  - `Find files from the last 7 days in Downloads`
- Directory Listing & Latest:
  - `what is inside Downloads`
  - `list folders on Desktop`
  - `latest PDF in Downloads`
- Snapshot Follow-Up Metadata:
  - `file 1 details`, `metadata of result 2`
- Safety Rejections:
  - Unapproved targets (`open Windows folder`, `search C:\Windows`, `find Downloads\..\..\Windows`) -> `PATH_OUTSIDE_APPROVED_ROOTS`
  - Compound follow-up actions (`Find PDF files in Downloads and delete them`) -> `UNSUPPORTED_COMPOUND_COMMAND`
  - Quoted negative strings (`Find "Do not delete.txt" in Documents`) -> literal filename preserved safely

## File-Type Groups (Extension Metadata Only)

Supported `file_type` aliases include `pdf`, `text`, `python`, `code`, `images`, `videos`, `audio`, `documents`, `spreadsheets`, `presentations`, `archives`, and `blender`. Matching inspects only filename/extension metadata and never opens file contents.
