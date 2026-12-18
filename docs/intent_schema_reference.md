# Intent & Schema Reference (Phase 05, Part 5.1)

## Routing Contracts

- **`RoutingRequest`**: `request_id`, `original_text`, `input_source`, `received_at`, `locale_hint`, `dry_run`, optional `structured_json_payload`.
- **`RoutingDecision`**: `request_id`, `status`, `route_type`, `intent_id`, `matched_rule_id`, `tool_proposal`, `existing_command_id`, `clarification`, `evidence`, `warnings`, `error_code`, `message`, `duration_ms`, `executed` (always `false` from router), `suggestions`, `locale_detected`.

### Statuses (`RoutingDecisionStatus`)
`MATCHED`, `CLARIFICATION_REQUIRED`, `NEGATED`, `INVALID_ARGUMENT`, `AMBIGUOUS`, `UNSUPPORTED`, `FEATURE_UNAVAILABLE`, `FALLBACK_REQUIRED`, `CANCELLED`, `INTERNAL_ERROR`.

### Route Types (`RouteType`)
`DETERMINISTIC_RULE`, `EXISTING_COMMAND`, `SESSION_CONTROL`, `CLARIFICATION`, `FUTURE_LOCAL_MODEL`, `NO_ACTION`.

## Key Intent Categories (`IntentCatalog`)

All tool-backed intents map strictly to verified registered `ToolRegistry` IDs (`108` intents across `88` rule definitions validated on startup):
- **Assistant / System / Control**: `assistant.stop` (`automation.stop`), `assistant.greet`, `assistant.help`, `system.cpu`, `system.memory`, `system.storage`, `system.resources`, `system.battery`, `diagnostics.doctor`, `network.status`, `network.diagnose`, restricted `power.*`
- **Applications & Windows**: `application.open` (`apps.open`), `application.status` (`apps.status`), `application.info` (`apps.info`), `application.list` (`apps.list`), `window.focus`/`minimize`/`maximize`/`restore`/`close`/`list`/`active`/`place`/`move_to_monitor`
- **Audio & Display**: `audio.volume.set` (`audio.set_volume`, `0..100`), `audio.volume.increase` (`1..50`), `audio.volume.decrease` (`1..50`), `audio.mute`, `audio.unmute`, `audio.volume.get`, `display.brightness.set` (`10..100`), `display.brightness.get`
- **Browser**: `browser.open_url`, `browser.navigate`, `browser.search.google`, `browser.search.youtube`, `browser.media.play_result` (`index 1..20`), `browser.result.open`, `browser.media.*`, `browser.tab.*`
- **Files, Text & GUI Typing**: `filesystem.search` (`files.find`), `filesystem.list_roots`, `filesystem.create_folder`, `filesystem.create_file`, `filesystem.rename`, `filesystem.text.read`/`create`/`initialize`/`append`/`replace_text`/`replace_content`, `desktop.text.type` (`text.type`)
- **Documents & Workflows**: `document.open`, `document.metadata`, `document.page_count`, `document.extract`, `document.search`, `document.status`, `workflow.list`/`inspect`/`preview`/`run`/`status`/`history`/`resume`/`preview_undo`/`undo`

## Inspection vs Dry-Run vs Execution

- `--route-only --command "..."`: Runs `BrainRouter.route()` only (`executed: false`); never executes tool handlers.
- `--command "... --dry-run"`: Executes validated proposal with `dry_run=True` through `ToolExecutor` dry-run paths.
- `--command "..."`: Normal routing + verified execution through `ToolExecutor`.
