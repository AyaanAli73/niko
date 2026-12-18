# JARVIS Lite — Browser Control Reference (Phase 03, Part 3.1)

## Capabilities Included in Part 3.1
- **Managed Browser Discovery (`browser.list_backends`)**: Detects installed Google Chrome (`chrome` channel) and Microsoft Edge (`msedge` channel) through Phase 02's `ApplicationRegistry` without recursive filesystem scanning or browser downloads.
- **Dedicated Managed Browser Launch (`browser.launch`)**: Launches Chrome (preferred) or Edge via Playwright (`sync_playwright().chromium.launch_persistent_context`) using a JARVIS-owned isolated profile (`ephemeral` default or optional `persistent` under `data/browser/profiles/`).
- **Safe Navigation (`browser.open_url`, `browser.navigate`)**: Validates URLs, resolves fixed HTTPS website aliases (`google`, `youtube`, `github`, `wikipedia`, `gmail`, `stackoverflow`) and valid bare domains, navigates cleanly, enforces redirect checks, and reports observed final URL, HTTP status, and page title.
- **Unmanaged System Browser Fallback (`browser.open_external_url` / `mode="default"`)**: Hands validated safe URLs to Python's `webbrowser` module when requested (`open <url> normally`, `open <url> in default browser`). Explicitly reports `INPUT_SUBMITTED` / `REQUESTED_ONLY` without claiming page verification.
- **Session Inspection & Owned Closure (`browser.status`, `browser.current_url`, `browser.page_info`, `browser.close`)**: Inspects live session/page state and gracefully closes only JARVIS-owned managed browser sessions.

## Explicitly Deferred to Later Parts (Not Implemented in Part 3.1)
- Google/YouTube search execution and query construction (`Part 3.2`)
- DOM-based element clicking, form submission, and search result ranking (`Part 3.3`)
- Media playback control and multi-tab orchestration (`Part 3.4`)
- Offline network retry workflows and full Phase 03 exit gate (`Part 3.5`)

## Supported Commands (English, Hindi, Hinglish)
- `launch automation browser` / `launch automation browser edge` / `open chrome in automation mode` / `automation browser kholo`
- `open youtube` / `youtube kholo` / `open google` / `open github` / `open wikipedia` / `open gmail` / `open stackoverflow`
- `open https://example.com` / `open google.com` / `navigate browser to https://example.com` / `visit url https://github.com`
- `open https://example.com normally` / `open youtube in default browser`
- `browser status` / `browser backends` / `current url` / `abhi kaunsa url khula hai` / `page info`
- `close automation browser` / `automation browser band karo`
