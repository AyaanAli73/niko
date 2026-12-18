# JARVIS Lite — Browser Automation Architecture (Part 3.1)

## Layering Overview
1. **Facade & Tool Integration (`jarvis_lite/tools/browser.py`, `catalog.py`)**:
   - Exposes `BrowserToolService` integrated into `ToolRegistry` (`browser.*` tools) and `ToolExecutor`.
   - Enforces `[automation].enabled`, `[automation].browser_enabled`, `[browser].enabled`, `[browser].allow_internet`, and `ResourceBudgetManager.evaluate_operation("browser_automation", estimated_ram_mb=250.0)`.
   - Never imports Playwright during JARVIS startup; `PlaywrightBrowserBackend` starts lazily only on managed browser actions.
2. **Backend Worker (`jarvis_lite/tools/browser_control/playwright_backend.py`)**:
   - Isolates `playwright.sync_api` inside one dedicated `threading.Thread` + `queue.Queue` pump (`jarvis-playwright-worker`) to satisfy Playwright's greenlet single-thread ownership on Python 3.14 Windows x64.
   - Connects strictly via installed browser channels (`chrome` or `msedge`) — never calls `playwright install` or downloads standalone browser binaries.
   - Cleans up `BrowserContext`, `Playwright`, and the worker thread on `close()` or `JarvisApplication.shutdown()`.
3. **Profile Isolation (`jarvis_lite/tools/browser_control/profile_manager.py`)**:
   - Ephemeral profiles under `data/browser/profiles/_ephemeral/` contain `.jarvis_browser_profile.json` and `.jarvis_profile.lock` and are deleted automatically on close.
   - Persistent profiles under `data/browser/profiles/jarvis_<browser>` validate ownership markers before reuse.
4. **Unmanaged Fallback (`jarvis_lite/tools/browser_control/webbrowser_backend.py`)**:
   - Invokes stdlib `webbrowser.open(url, new=2, autoraise=True)` after full URL validation and marks `verification_level=REQUESTED_ONLY`.
5. **Session Lifecycle (`jarvis_lite/tools/browser_control/session_manager.py`)**:
   - Tracks single active managed session across `NOT_STARTED -> STARTING -> RUNNING -> CLOSING -> CLOSED / DISCONNECTED / FAILED`.
