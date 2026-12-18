# JARVIS Lite — Google & YouTube Search Tools Reference (Phase 03, Part 3.2)

## Supported Providers
- **Google (`google`)**: `https://www.google.com/search?q=<encoded_query>` (aliases: `google`, `google search`, `गूगल`). Default provider (`[search].default_provider = "google"`).
- **YouTube (`youtube`)**: `https://www.youtube.com/results?search_query=<encoded_query>` (aliases: `youtube`, `yt`, `youtube search`, `यूट्यूब`).

## Command Patterns
- **English**: `search Google for Python tutorial`, `search Python tutorial on Google`, `YouTube search Blender animation`, `google Python tutorials`, `search for Python tutorials`, `search Python in normal browser`.
- **Hinglish**: `Google par Python tutorial search karo`, `Google pe Python tutorial dhundo`, `YouTube par Blender animation search karo`, `YouTube mein C++ tutorial search kar do`, `Python coding kaise sikhe search karo`.
- **Hindi (Devanagari)**: `गूगल पर राजस्थान का इतिहास खोजो`, `यूट्यूब पर ब्लेंडर ट्यूटोरियल खोजो`, `जार्विस, गूगल पर पाइथन ट्यूटोरियल सर्च करो`.
- **Quoted Payloads & Flags**: `search Google for "Google Chrome"`, `search Google for "why not use Python"`, `Google par C++ tutorial search karo --dry-run`, `search Google for "shutdown computer" --dry-run`.
- **Session Context & Repeat**: `last search`, `last YouTube search`, `maine abhi kya search kiya`, `repeat last search`, `search again`, `clear search context`.

## Browser Modes & Limitations
- **`managed` (Default)**: Reuses JARVIS Playwright browser session, observes final URL and HTTP status, verifies destination host/path and decoded query match (`SEARCH_NAVIGATION_VERIFIED`). Does **not** inspect, rank, click, or play search result items (`result_content_verified = false`, scheduled for Part 3.3/3.4).
- **`default` (Normal OS Browser)**: Dispatches verified search URL via stdlib `webbrowser` (`SEARCH_NAVIGATION_REQUESTED` / `INPUT_SUBMITTED`, `navigation_verified = false`).

## Error Codes
`SEARCH_PROVIDER_NOT_FOUND`, `SEARCH_PROVIDER_DISABLED`, `SEARCH_QUERY_MISSING`, `SEARCH_QUERY_INVALID`, `SEARCH_QUERY_TOO_LONG`, `SEARCH_QUERY_ENCODING_FAILED`, `SEARCH_URL_INVALID`, `SEARCH_DESTINATION_MISMATCH`, `SEARCH_QUERY_MISMATCH`, `SEARCH_CONTEXT_NOT_FOUND`, `SEARCH_NAVIGATION_FAILED`, `SEARCH_VERIFICATION_UNAVAILABLE`, `SEARCH_TIMEOUT`, `SEARCH_RATE_LIMITED`, `SEARCH_USER_ATTENTION_REQUIRED`, `UNSUPPORTED_COMPOUND_COMMAND`.
