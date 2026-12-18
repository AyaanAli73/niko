# Managed Browser Tabs & Navigation History Reference (Phase 03, Part 3.4)

## Overview
Managed tab and history operations (`jarvis_lite/tools/browser_control/tabs/`) operate exclusively inside the single JARVIS-owned Playwright `BrowserContext` worker thread.

## Tab Identity & Lifecycle
- Stable per-session IDs (`P1`, `P2`, ...) are tracked across open pages alongside 1-based open-tab indices (`1..N`) and per-tab `navigation_generation` counters.
- Navigations (`navigate`, `back`, `forward`, `reload`, frame navigation) increment `navigation_generation` and invalidate stale media/tab expectations (`TAB_STATE_STALE`).
- **Resource Cap**: `[browser_tabs].max_managed_tabs = 4` (bounded `1..10`) prevents tab explosion on lightweight CPU/RAM machines (`TAB_LIMIT_REACHED`).
- **Popup Policy**: `[browser_tabs].popup_policy = "validate_and_register"` screens unexpected popups through `validate_redirect_url` and `max_managed_tabs` before closing unsafe/over-limit popups; `"deny_unmanaged"` closes all unexpected popups immediately.

## Registered Tools
- **Tabs**: `browser.tabs_list`, `browser.tabs_new`, `browser.tabs_select`, `browser.tabs_next`, `browser.tabs_previous`, `browser.tabs_close`.
- **History**: `browser.back`, `browser.forward`, `browser.reload`.
- **Media**: `browser.media_status`, `browser.media_play`, `browser.media_pause`, `browser.media_resume`, `browser.media_toggle`, `browser.media_enter_fullscreen`, `browser.media_exit_fullscreen`, `browser.media_set_volume`, `browser.media_mute`, `browser.media_unmute`, `browser.media_seek_relative`, `browser.media_seek_to`, `browser.media_set_speed`.

## Safety & Confirmation Rules
- Closing a tab (`browser.tabs_close`) requires explicit confirmation (`TAB_CLOSE_REQUIRES_CONFIRMATION`) when `[browser_tabs].require_close_confirmation = true`. `LOCAL_AI` and `WORKFLOW` callers cannot bypass this with `arguments={"confirmed": true}` without a trusted `confirmation_reference`.
- Closing the last remaining managed tab is blocked (`TAB_OPERATION_DISABLED`); callers must use `browser.close` to shut down the session cleanly.
- `browser.back`, `browser.forward`, and `browser.reload` attach Playwright route/request/response guards and reject blocked schemes or local-network/cloud-metadata redirects (`HISTORY_REDIRECT_BLOCKED`).
