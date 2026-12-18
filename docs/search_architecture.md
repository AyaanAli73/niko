# JARVIS Lite — Search Tools Architecture (Phase 03, Part 3.2)

## Pipeline Architecture
1. **Deterministic Command Parsing (`search_parser.py`, `commands/parser.py`)**: Identifies search intent, provider, literal query, `--dry-run`, browser mode, negation, compound actions, and future result-selection requests (`Part 3.3+`).
2. **Typed Registry & Execution (`tools/catalog.py`, `ToolExecutor`)**: Exposes `browser.search_google`, `browser.search_youtube`, `browser.search`, `browser.search_status`, `browser.repeat_search`, `browser.clear_search_context` with `sensitive=True` on `query`.
3. **Validation & URL Building (`query_validation.py`, `url_builder.py`, `providers.py`)**: Enforces character/UTF-8 bounds (`300 chars / 1200 bytes`), preserves case/Unicode/punctuation, encodes once with `urllib.parse.urlencode(quote_via=quote_plus)`, and validates final destination via Part 3.1 `validate_navigation_target`.
4. **Browser Integration (`search_service.py` -> `BrowserToolService`)**: Reuses existing managed Playwright session or dispatches to stdlib `webbrowser`, respecting a bounded combined deadline.
5. **Verification (`search_verification.py`)**: Verifies scheme, approved host allowlist, search path, HTTP status (including `429`), consent/login redirects (`USER_ATTENTION_REQUIRED`), and exact decoded query round-trip via `urllib.parse.parse_qsl`.
6. **In-Memory Session State (`search_state.py`)**: Tracks requested, accepted-external, and verified searches in memory only; cleared on `clear search context` or `JarvisApplication.shutdown()`.
7. **Privacy**: Queries and full search URLs are omitted from default logs (`query_length`, `query_reference`, and outcome only). Online searches naturally transmit the requested query to Google or YouTube over HTTPS.
