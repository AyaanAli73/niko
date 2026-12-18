# JARVIS Lite — Clipboard Preservation & Safety Reference (Phase 04, Part 4.3)

## 1. Policy Defaults
Clipboard paste fallback (`text.type(..., use_clipboard_fallback=True)`) is **disabled by default**:
- `[text_gui].allow_clipboard_fallback = false`
- `[text_gui].preserve_clipboard = true`
- `[text_gui].allow_unpreservable_clipboard = false`
- Permission required: `text.clipboard_paste`

Direct `SendInput` (`KEYEVENTF_UNICODE`) is always the default typing path so user clipboard state is never touched.

## 2. Short-Lived Clipboard Transaction (`clipboard_transaction.py`, `clipboard_adapter.py`)
When `allow_clipboard_fallback = true` and `use_clipboard_fallback = true`:
1. **Format Enumeration (`inspect_snapshot`)**: Calls `OpenClipboard`, `GetClipboardSequenceNumber()`, and `EnumClipboardFormats()`. If non-plain-text formats are present (images, `CF_HDROP` file drops, RTF, HTML, custom app data) and `allow_unpreservable_clipboard = false`, refuses immediately with `CLIPBOARD_PRESERVATION_UNSUPPORTED`.
2. **Focus Check**: Confirms target window remains foreground before modifying clipboard.
3. **Scoped Write & Sequence Capture**: Writes temporary `CF_UNICODETEXT` payload (`GlobalAlloc(GMEM_MOVEABLE)` UTF-16 null-terminated string) and captures `seq_after_set = GetClipboardSequenceNumber()`.
4. **Paste Execution & Conflict Guard**: Re-verifies foreground focus and asserts live `GetClipboardSequenceNumber() == seq_after_set`. If an external application or clipboard manager modified the clipboard concurrently, aborts with `CLIPBOARD_CHANGED_EXTERNALLY` without clobbering newer user data.
5. **Conditional Restoration (`finally`)**: Restores original `CF_UNICODETEXT` (or clears clipboard if originally empty) **only** if the sequence number still matches `seq_after_set`. Never restores stale data over external clipboard updates.
6. Typed text payloads and prior clipboard contents are never persisted to logs or disk.
