# JARVIS Lite — Unified Tool Registry Reference (Phase 02, Part 2.5)

## 1. Purpose
`ToolRegistry` (`jarvis_lite/tools/registry.py`) and `catalog.py` provide the single authoritative registry for all implemented Phase 01 & Phase 02 tools (`namespace.operation`), enforcing typed argument schemas, bounded timeouts, permissions, confirmations, and verification policies.

## 2. Registered Namespaces
- **`apps.*`** (`APPLICATION`): `apps.list`, `apps.info`, `apps.status`, `apps.open`
- **`windows.*`** (`WINDOW`): `windows.list`, `windows.active`, `windows.inspect`, `windows.focus`, `windows.minimize`, `windows.maximize`, `windows.restore`, `windows.move`, `windows.resize`, `windows.place`, `windows.move_to_monitor`, `windows.close`
- **`monitors.*` & `display.*`** (`DISPLAY`): `monitors.list` (enabled), `display.list`, `display.get_brightness`, `display.set_brightness` (`display.enabled = false` by default)
- **`mouse.*`** (`MOUSE`): `mouse.position`, `mouse.move`, `mouse.move_relative`, `mouse.click`, `mouse.double_click`, `mouse.scroll`, `mouse.drag`
- **`keyboard.*`** (`KEYBOARD`): `keyboard.press`, `keyboard.repeat`, `keyboard.shortcut`, `keyboard.type_text`
- **`audio.*`** (`AUDIO`): `audio.get_volume`, `audio.set_volume`, `audio.increase_volume`, `audio.decrease_volume`, `audio.get_mute`, `audio.mute`, `audio.unmute`, `audio.list_devices`
- **`battery.*` & `power.*`** (`POWER`): `battery.status`, `power.status` (read-only enabled), plus `power.lock`, `power.sleep`, `power.hibernate`, `power.shutdown`, `power.restart` (disabled by default security policy)
- **`media.*`** (`MEDIA`): `media.status`, `media.play`, `media.pause`, `media.next`, `media.previous` (`media.enabled = false` by default)
- **`browser.*`** (`BROWSER`, Part 3.1): `browser.list_backends`, `browser.status`, `browser.launch`, `browser.open_url`, `browser.navigate`, `browser.open_external_url`, `browser.current_url`, `browser.page_info`, `browser.close`
- **`browser.search*`** (`BROWSER`, Part 3.2): `browser.search_google`, `browser.search_youtube`, `browser.search`, `browser.search_status`, `browser.repeat_search`, `browser.clear_search_context`
- **`files.*`** (`FILES`, Parts 4.1–4.3): `files.list_roots`, `files.find`, `files.list_directory`, `files.get_metadata`, `files.find_latest`, `files.search_status`, `files.clear_search_context`, `files.create_folder`, `files.create_file`, `files.rename_file`, `files.rename_folder`, `files.inspect_mutation`, `files.last_mutation`, `files.mutation_capabilities`, `files.read_text`, `files.create_text`, `files.initialize_text`, `files.append_text`, `files.replace_text`, `files.replace_content`, `files.preview_edit`, `files.last_edit`
- **`text.*`** (`TEXT`, Part 4.3): `text.type`, `text.inspect_target`
- **`documents.*`** (`DOCUMENTS`, Part 4.4): `documents.open`, `documents.get_metadata`, `documents.status`, `documents.inspect_viewers`, `documents.clear_context`, `documents.pdf_metadata`, `documents.pdf_page_count`, `documents.pdf_extract_text`, `documents.pdf_search`
- **`workflows.*`** (`WORKFLOWS`, Part 4.5): `workflows.list`, `workflows.inspect`, `workflows.preview`, `workflows.run`, `workflows.status`, `workflows.history`, `workflows.resume`, `workflows.preview_undo`, `workflows.execute_undo`
- **`automation.stop`** (`AUTOMATION_CONTROL`): Emergency cancellation signal callable independently of execution locks
- **`system.*` & `diagnostics.*`**: `system.memory`, `system.cpu`, `system.storage`, `system.resources`, `diagnostics.doctor`
- **Hybrid Fast Command Router (`jarvis_lite/brain/`, Part 5.1)**: All `BrainRouter` rules map `IntentCatalog` intents to existing canonical `ToolRegistry` IDs and validate proposals via `validate_tool_proposal` without invoking tool handlers directly; all executions proceed solely through `ToolExecutor`.
- **Structured AI Action Planner (`jarvis_lite/brain/planning/`, Part 5.3)**: Derives sanitized compact candidate catalogs (`34` operational eligible tools out of `145` registered under current config, excluding `power.*`, `keyboard.*`, `mouse.*`, `text.*`, file writes/renames, and restricted tools) from `ToolRegistry`, binds proposals to immutable `CandidateCatalogSnapshot` hashes, validates independently, and executes only confirmed proposals through `AIExecutionBridge` -> `ToolExecutor`.

## 3. Inspection & Schema Export
```powershell
.\.venv\Scripts\python.exe -m scripts.inspect_tools --available
.\.venv\Scripts\python.exe -m scripts.inspect_tools --tool audio.set_volume --json
.\.venv\Scripts\python.exe -m scripts.export_tool_schemas --available --compact --json
```
