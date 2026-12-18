# JARVIS Lite — Automation Security Model

## Core Security Boundaries
1. **Finalized Registry (`ToolRegistry.finalize()`)**: No user command or model output can register arbitrary callables or handlers at runtime.
2. **Strict JSON Request Parsing**: `parse_tool_request_json` blocks duplicate keys, `NaN`/`Infinity`, nesting `> 16`, payloads `> 16 KiB`, `eval`/`pickle`, and forged privilege/provenance fields (`input_source`, `permissions`, `bypass_confirmation`).
3. **Fail-Closed Permissions (`ToolPermissionService`)**: Unrecognized permissions are denied; `ToolRiskLevel.RESTRICTED` is blocked; shell/Python/elevation overrides in config fail validation (`SECURITY_POLICY_VIOLATION`).
4. **Operation-Specific Single-Use Confirmations**:
   - Graceful window close (`windows.close`) requires bound HWND/PID/session confirmation (`ConfirmationManager`).
   - High-volume audio (`> 80%`) requires single-use session confirmation (`AudioConfirmationManager`).
   - Restricted OS power transitions (`power.shutdown`, etc.) stay disabled by default and reject `--force`.
5. **Defense in Depth**: Existing Part 2.1–2.4 guards (executable validation, protected-window rejection, terminal typing prohibition, corner fail-safe, hotkey `RegisterHotKey`, owned-input LIFO cleanup, endpoint ID binding) remain active inside native adapters.
6. **Privacy Logging**: Sensitive fields (`keyboard.type_text.text`) are marked `sensitive=True` and redacted in logs.
