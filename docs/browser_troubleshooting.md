# JARVIS Lite — Browser Automation Troubleshooting (Phase 03)

## Common Issues & Diagnostics
1. **Run Read-Only Browser, Network & Failure Inspections**:
   ```powershell
   .\.venv\Scripts\python.exe -m scripts.inspect_browser
   .\.venv\Scripts\python.exe -m scripts.inspect_network --status --policies
   .\.venv\Scripts\python.exe -m scripts.inspect_browser_failures --recovery-policies
   ```
2. **Playwright Installed, Browser Missing (`BROWSER_NOT_FOUND`)**:
   - Install Google Chrome or Microsoft Edge on Windows. JARVIS Lite never runs `playwright install` to download duplicate Chromium binaries.
3. **Offline Network (`INTERNET_UNAVAILABLE_LIKELY`) vs Website Unreachable (`DESTINATION_UNREACHABLE`)**:
   - Use `network status` (local-only, zero external calls) or `diagnose Google connection` (requires explicit `[network].allow_external_probes = true` + authorization). Local OS commands remain unaffected offline.
4. **DNS / TLS Errors (`DNS_ERROR`, `TLS_ERROR`)**:
   - JARVIS preserves strict HTTPS certificate validation and stops unsafe navigation instead of downgrading to HTTP or enabling `ignore_https_errors`.
5. **Login, Consent, CAPTCHA, or Rate Limit (`LOGIN_REQUIRED`, `CONSENT_REQUIRED`, `CAPTCHA_OR_CHALLENGE`, `RATE_LIMITED`)**:
   - Complete manual verification directly in the managed browser window, then run `recheck current page` (`browser.recovery_reinspect`). Do not expect JARVIS to bypass credentials, consent dialogs, or challenges.
6. **Unsupported Layout (`DOM_LAYOUT_UNRECOGNIZED`) vs Empty Results (`EMPTY_RESULTS_CONFIRMED`)**:
   - If Google/YouTube layout shifts outside supported containers, JARVIS refuses arbitrary fallback clicks cleanly.
7. **Browser Disconnected or Media Buffering (`BROWSER_DISCONNECTED`, `VIDEO_PAGE_OPENED_PLAYBACK_PENDING`)**:
   - Run `restart automation browser` / `confirm browser restart` to open a clean managed session, or recheck media state with `video status`.
8. **Opt-In Real Browser Verification & Quality Gate**:
   ```powershell
   .\.venv\Scripts\python.exe -m scripts.browser_failure_smoke_test --save-evidence --json
   .\.venv\Scripts\python.exe -m scripts.browser_quality_gate --full --save-report
   ```
