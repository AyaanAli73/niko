# JARVIS Lite — Structured Action Schema Specification (`AIProposal` v1)

## 1. Proposal Envelope Variants
Every structured planner response must be **strictly one UTF-8 JSON object** (`<= 8192` bytes, depth `<= 12`) matching `schema_version = 1` and one of four mutually exclusive kinds:

1. **Action Proposal** (`action`):
```json
{"schema_version":1,"kind":"action","tool_id":"apps.open","arguments":{"alias":"vscode"}}
```
2. **Clarification Request** (`clarification` — zero side effects):
```json
{"schema_version":1,"kind":"clarification","question":"Which application should I open?"}
```
3. **Informational Answer** (`answer` — zero side effects):
```json
{"schema_version":1,"kind":"answer","text":"Python is a programming language."}
```
4. **Unsupported Operation** (`unsupported` — zero side effects):
```json
{"schema_version":1,"kind":"unsupported","reason":"The requested operation is not available."}
```

## 2. Strict JSON Parsing & Schema Guards (`strict_json.py` & `proposal_parser.py`)
- Rejects leading/trailing non-whitespace prose (no fragment extraction or auto-closing braces).
- Rejects duplicate JSON object keys (`AI_JSON_DUPLICATE_KEY`), multiple objects, lone surrogates, `NaN`, `Infinity`, `-Infinity`, and `schema_version = true`.
- Rejects truncated completions where `finish_reason == "length"` (`AI_RESPONSE_TRUNCATED`).
- Scans recursively to block forged keys (`permission_granted`, `authorized`, `admin`, `force`, `bypass_confirmation`, `security_override`, `tool_calls`, `steps`, `shell_command`, `python_code`).

## 3. Canonical Part 5.3 Error Codes
`AI_PLANNER_DISABLED`, `AI_CATALOG_EMPTY`, `AI_CATALOG_INVALID`, `AI_CATALOG_STALE`, `AI_CONTEXT_LIMIT_EXCEEDED`, `AI_STRUCTURED_GENERATION_UNAVAILABLE`, `AI_RESPONSE_TRUNCATED`, `AI_JSON_INVALID`, `AI_JSON_DUPLICATE_KEY`, `AI_SCHEMA_INVALID`, `AI_PROPOSAL_KIND_INVALID`, `AI_TOOL_UNKNOWN`, `AI_TOOL_NOT_IN_CATALOG`, `AI_TOOL_NOT_ELIGIBLE`, `AI_ARGUMENT_INVALID`, `AI_ARGUMENT_NOT_GROUNDED`, `AI_INTENT_MISMATCH`, `AI_PERMISSION_DENIED`, `AI_CONFIRMATION_REQUIRED`, `AI_CONFIRMATION_EXPIRED`, `AI_PROPOSAL_ALREADY_CONSUMED`, `AI_EXECUTION_DISABLED`, `AI_EXECUTION_CANCELLED`.
