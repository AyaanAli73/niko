# JARVIS Lite — AI Tool Calling Reference (Phase 05, Part 5.3)

## 1. Hybrid Execution Flow
1. **Deterministic Fast Path (`BrainRouter.route`)**: Clear English, Hindi, and Hinglish commands (`Chrome kholo`, `Volume 40 kar do`, `Downloads mein PDF dhundo`, `Chrome mat kholo`) always run deterministically without loading the language model.
2. **Candidate Selection (`CandidateSelector`)**: Unresolved eligible prompts build a compact 4–6 tool `CandidateCatalogSnapshot` derived directly from the frozen `ToolRegistry`.
3. **Constrained Structured Generation (`StructuredGenerator`)**: Sends compact system prompt, domain examples, and strict `json_schema` `response_format` (`temperature = 0.0`, `max_output_tokens = 128`, `stream = false`) to the loopback-only `llama-server.exe`.
4. **Independent Validation (`ProposalValidator`)**: Performs 18-step checks (`strict_json` -> `parse_ai_proposal` -> snapshot/policy hash -> exact `ToolRegistry` lookup -> availability -> `validate_tool_request` -> `IntentGuard` -> `ArgumentGrounding` -> `ToolPermissionService`).
5. **Authorization & Single-Use Execution (`AIAuthorizationManager` + `AIExecutionBridge`)**:
   - `preview_only` (default): Never executes desktop actions.
   - `confirm_each_action`: Issues a 60s single-use `PendingAIProposal` and returns `REQUIRES_CONFIRMATION`. Only explicit user confirmation (`planner confirm <id>`) routes a canonical `ToolRequest` (`TrustedInputSource.LOCAL_AI`) through `ToolExecutor`.

## 2. Eligible vs Excluded Capabilities
- **Model-Eligible (`34` operational tools on host under current config)**: Approved `apps.open`/`status`/`list`, `windows.focus`/`minimize`/`maximize`/`restore`/`list`/`active`, `audio.*`, `browser.open_url`/`search_google`/`search_youtube`/`media_*`/`tabs_list/new/next/previous`, `files.find`/`find_latest`/`list_roots`, `documents.open`/`get_metadata`/`status`, and reviewed named workflows (`workflows.run`).
- **Excluded from AI Exposure**: `power.*`, `keyboard.*`, `mouse.*`, `text.type`, `windows.close`, `browser.tabs_close`, `files.create_*`/`rename_*`/`append_*`/`replace_*`, `network.diagnose`, and all arbitrary code/shell operations.

## 3. CLI & Interactive Planner Commands
- `--command "<text>" --plan-only [--json]`: Inspect structured generation + validation without executing tools.
- `planner status`: Inspect planner enablement, effective policy mode, and eligible tool count without loading the model.
- `planner pending`: List unconsumed pending proposals in the active session.
- `planner confirm [<proposal_id>]`: Explicitly confirm and execute a single pending proposal via `ToolExecutor`.
- `planner cancel [<proposal_id>]`: Cancel pending proposals without executing any action.
