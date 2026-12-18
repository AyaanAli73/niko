# JARVIS Lite — Offline PDF Extraction Architecture (Phase 04, Part 4.4)

## 1. Optional Pure-Python Dependency Strategy
- **Package**: `pypdf==7.3.1` declared optionally in `requirements/documents.txt` (`Requires-Python >= 3.10`, Python 3.14 compatible pure-Python wheel, zero transitive runtime dependencies).
- **Default Policy**: Not installed unless explicitly authorized. When absent (`inspect_pdf_dependency()["available"] == False`) or when `[documents.pdf].extraction_enabled = false`, PDF parsing operations fail gracefully with `PDF_DEPENDENCY_UNAVAILABLE` or `PDF_EXTRACTION_DISABLED` while document opening and basic metadata remain operational.
- **Startup Budget**: `pypdf` is never imported during `JarvisApplication` startup, `ToolRegistry` loading, or `doctor` checks.

## 2. Parent-Validated Snapshot + Isolated Worker Subprocess
1. **Parent Validation (`pdf/reader.py`)**: Verifies approved root + `allow_pdf_extract` (or `allow_content_read`), checks non-reparse/non-cloud status, verifies `size <= max_input_bytes` (default 10 MiB), confirms `%PDF-1.` magic bytes, hashes SHA-256 into `ImmutablePdfSnapshot`, and closes the file descriptor before starting a worker.
2. **Short-Lived Worker (`pdf/worker_manager.py` -> `pdf/worker.py`)**:
   - Launches `sys._base_executable` (single CPython process on Windows venvs so `ActiveProcessLimit=1` holds cleanly without child `venvlauncher.exe` spawning) with minimal environment and `CREATE_NO_WINDOW`.
   - **Windows Job Object Enforcement (`pdf/resource_limits.py`)**: Before any untrusted PDF bytes are transmitted over `stdin` and before `pypdf` is imported, attaches a Win32 Job Object (`CreateJobObjectW` + `SetInformationJobObject`) configuring `ProcessMemoryLimit`, `JobMemoryLimit` (default 256 MiB clamped by `PerformanceConfig`), `ActiveProcessLimit = 1`, and `JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE`. If `[documents.pdf].require_worker_resource_controls = true` and Job Object assignment fails, the worker is aborted immediately (`PDF_WORKER_RESOURCE_CONTROL_FAILED`).
   - Streams JSON header + raw PDF bytes via `stdin` (never passes arbitrary filesystem paths to worker).
   - Caps `stdout` reads (`max_stdout_bytes = 2 MiB`), enforces monotonic timeout (`15s` default, `30s` max) and cooperative `cancel_token`, verifies worker exit cleanup, and revalidates `verify_source_matches_snapshot()` post-worker.

## 3. Bounded 1-Based Page Extraction & Scanned PDF Classification
- Page indices and ranges (`page`, `start_page`..`end_page`) are strictly 1-based inclusive integers (`bool`, `0`, negatives, reversed ranges -> `INVALID_PAGE_RANGE`; beyond actual page count -> `PAGE_OUT_OF_RANGE`; span > `max_pages_per_request` or document > `max_document_pages` -> `PDF_PAGE_LIMIT_REACHED`).
- Per-page character cap (`8000`) and total budget (`20000`) prevent context overflow cleanly.
- Empty pages with image `/XObject` resources are reported honestly as `IMAGE_ONLY_SUSPECTED` (deferring OCR to Phase 08); empty text-layer pages report `EMPTY_TEXT`.
- Encrypted/password-protected PDFs are rejected (`PDF_ENCRYPTED`) with `allow_encrypted_extraction = false`.
