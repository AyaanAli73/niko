# Window Automation Architecture (Phase 02, Part 2.2)

## Pipeline
`CommandService` → `WindowCommandHandler` → `WindowToolService` (`jarvis_lite/tools/windows.py`) → `WindowTargetResolver` (temporary `W1..Wn` or `ApplicationRegistry` process-verified match) → `validate_window_eligible` & `revalidate_target_identity` (HWND + PID + process creation time) → `ConfirmationManager` (for `CLOSE`) → `win32_window_api` / `win32_monitor_api` (`ctypes`) → `WindowActionVerifier`.

## Security & Stale-Handle Guarantees
- Windows are associated via verified process names/IDs from `ApplicationRegistry`, never by window title matching alone.
- Protected shell/UAC/credential window classes (`Shell_TrayWnd`, `Progman`, `WorkerW`, `consent.exe`, `logonui.exe`) and JARVIS's own PID are rejected.
- `CLOSE` requires a single-use, expiring, HWND-bound confirmation and sends `WM_CLOSE` only (never `TerminateProcess` or `psutil.Process.kill()`).
- Window titles are omitted from ordinary logs (`include_private_titles_in_logs = false`).
