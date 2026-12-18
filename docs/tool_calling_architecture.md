# JARVIS Lite — Unified Tool Calling Architecture

## Execution Pipeline
```
Caller (CLI Text / Structured JSON / Future AI Planner)
          |
          +--> Command Router -> parsed_command_to_tool_request() --+
          |                                                         v
          +--> parse_tool_request_json() (16 KiB, no duplicates, finite JSON)
                                  |
                                  v
                           ToolRequest (untrusted data only)
                                  +
                     Trusted ExecutionContext (session, provenance, config)
                                  |
                                  v
                     ToolExecutor.execute(request, context)
                       1. Cancellation pre-check
                       2. Registry lookup & finalized check
                       3. Strict argument schema validation
                       4. Availability check (platform, deps, config flags)
                       5. Centralized permission check
                       6. Dry-run preview vs live mutation gate
                       7. Resource admission (`ResourceBudgetManager`)
                       8. Bounded monotonic deadline & exclusive lock
                       9. Registered backend adapter -> Verification -> ActionResult
```

## Provenance Separation
- `ToolRequest` never carries authorization (`input_source`, `permissions`, `bypass_confirmation`, `handler`, and `admin` are rejected by `parse_tool_request_json`).
- Trusted provenance (`CLI_INTERACTIVE`, `CLI_ONESHOT`, `VOICE`, `DESKTOP_GUI`, `LOCAL_AI`, `WORKFLOW`, `INTERNAL_TEST`) lives strictly in `ExecutionContext`.
- Future `LOCAL_AI` / `WORKFLOW` callers cannot bypass confirmations or disabled power/display/media guards.
