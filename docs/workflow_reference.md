# JARVIS Lite — Reusable Workflows Reference (Phase 04, Part 4.5)

## 1. Overview
Phase 04, Part 4.5 provides a reviewed, declarative workflow orchestration layer combining validated `ToolRegistry` tools into reusable desktop sequences. Every step executes strictly through `ToolExecutor` under existing tool schemas, permissions, confirmations, timeouts, and emergency cancellation.

## 2. Built-In Reviewed Workflows (`config/workflows/`)
| Workflow ID | Category | Parameters | Tools Orchestrated | Confirmation |
|---|---|---|---|---|
| `coding_workspace` | `DEVELOPMENT` | Optional `open_browser`, `browser`, `document_root`, `document_path` | `apps.open`, `documents.open` | Step-specific if needed |
| `python_project_setup` | `DEVELOPMENT` | `root` (`approved_root_id`, required), `project_name` (`safe_folder_name`, required) | `files.create_folder`, `files.create_file`, `files.initialize_text`, `apps.open` (`vscode`), `documents.open` | Workflow plan + target validation |
| `web_project_setup` | `DEVELOPMENT` | `root` (`approved_root_id`, required), `project_name` (`safe_folder_name`, required) | `files.create_folder`, `files.create_file`/`initialize_text` (`index.html`, `style.css`, `script.js`), `apps.open` (`vscode`), `documents.open` | Workflow plan + target validation |
| `study_workspace` | `STUDY` | Optional `editor` (`notepad`/`vscode`), `document_root`, `document_path`, `open_browser`, `volume_percent` (`0..80`) | `apps.open`, `documents.open`, `audio.set_volume` | Preserves per-tool policy |
| `open_selected_pdf` | `DOCUMENTS` | `root` (default `downloads`), optional `query`, `index` (default `1`), optional `viewer` | `files.find`, `documents.open` | None by default (read + open) |

## 3. Registered Tool IDs (`workflows.*`)
- `workflows.list` — List registered workflows and real capability availability.
- `workflows.inspect` — View parameters, permissions, and missing prerequisites for one workflow.
- `workflows.preview` — Compile parameters, run full preflight (including symbolic future paths), and issue bound confirmation without mutations.
- `workflows.run` — Compile, preflight, confirm, and execute steps sequentially through `ToolExecutor`.
- `workflows.status` / `workflows.history` — Read session-local `WorkflowExecutionReceipt` records.
- `workflows.resume` — Resume strictly `AWAITING_CONFIRMATION` or `PAUSED_FOR_USER` runs without replaying completed steps.
- `workflows.preview_undo` — Inspect non-destructive recovery options and eligible rename reversals cleanly.
- `workflows.execute_undo` — Execute one verified, confirmed, no-overwrite compensation action (creates its own receipt).

## 4. Multilingual Command Examples
- **English**: `List workflows`, `Run coding workspace --dry-run`, `Create Python project DemoProject in Projects`, `Run web project setup for Portfolio`, `Preview Python project workflow`, `Show last workflow`, `Resume workflow`, `Preview undo`, `Stop workflow`
- **Hinglish**: `Jarvis mera coding workspace ready karo`, `Python project setup karo`, `Projects mein DemoProject naam ka Python project banao`, `Available workflows dikhao`, `Workflow rok do`, `Last workflow ke undo options dikhao`
- **Hindi**: `कोडिंग वर्कस्पेस तैयार करो`, `नया पाइथन प्रोजेक्ट बनाओ`, `उपलब्ध वर्कफ्लो दिखाओ`, `वर्कफ्लो रोक दो`, `पिछला वर्कफ्लो दिखाओ`
