# JARVIS Lite — Document & PDF Security Boundaries (Phase 04, Part 4.4)

## 1. Defense-in-Depth Invariants (`config/validator.py`)
The configuration validator permanently blocks disabling any of these Part 4.4 security invariants:
- `[documents]`: `require_verified_handler = true`, `require_approved_root = true`, `allow_remote_documents = false`, `allow_executable_opening = false`, `allow_document_upload = false`.
- `[documents.pdf]`: `require_worker_resource_controls = true`, `allow_encrypted_extraction = false`, `allow_ocr = false`, `allow_external_resources = false`, `persist_extracted_text = false`, `log_document_contents = false`.

## 2. Strictly Separated Authorization Flags
Approving one operation **never** grants another:
- Root search approval (`[files.roots.<id>].approved = true`) does **not** permit opening documents (`allow_document_open = false` by default).
- Document opening (`allow_document_open = true`) does **not** permit PDF text/metadata inspection (`allow_pdf_extract = false` by default).
- Opening `.py`/`.js`/`.html`/`.css`/`.json` source files stays off (`allow_source_editor_opening = false`) and never uses Windows file associations (`ShellExecuteExW` blocked for `SOURCE_CODE`; explicit approved editor `notepad`/`vscode` required).

## 3. Dangerous Format, Handler, and Untrusted-Data Controls
- Blocks `.exe`, `.bat`, `.cmd`, `.ps1`, `.vbs`, `.hta`, `.lnk`, `.url`, macro-enabled Office formats (`.docm`, `.xlsm`, `.pptm`), and credential/key filenames (`.env`, `.pem`, `.key`, `credentials.json`, `secrets.txt`).
- Windows association discovery uses read-only `AssocQueryStringW` (`shlwapi.dll`) and `winreg` ProgID inspection, refusing shell/script handlers (`cmd.exe`, `powershell.exe`, `wscript.exe`, `mshta.exe`, `python.exe`) with `DOCUMENT_ASSOCIATION_UNVERIFIED`.
- Document activation uses fixed `lpVerb="open"` (`ShellExecuteExW`) or separated `argv` (`subprocess.Popen(..., shell=False)`), never `shell=True`.
- Extracted PDF text and metadata are treated strictly as untrusted literal data (control characters stripped from metadata) and never logged (`log_document_contents = false`) or executed.
