# Browser Media Playback Architecture (Phase 03, Part 3.4)

## Overview
Part 3.4 introduces verified HTML5 and YouTube browser media playback controls operating strictly within JARVIS-managed Playwright sessions (`BrowserSessionManager` + `PlaywrightBrowserBackend`).

## Components
- **`jarvis_lite/tools/browser_control/media/_dom_scripts.py`**: Immutable internal JS inspection and bounded HTML5 DOM control scripts. Arbitrary user JavaScript execution is never exposed.
- **`jarvis_lite/tools/browser_control/media/media_detector.py`**: Extracts finite-safe `MediaState` snapshots (`NaN`/`Infinity` converted to `null`/`0.0`), ignores zero-size/hidden/ad elements, detects `.ytp-ad-showing`, and rejects multiple visible primary players with `MEDIA_TARGET_AMBIGUOUS`.
- **`jarvis_lite/tools/browser_control/media/youtube_player.py` & `html5_player.py`**: Player adapters preferring semantic controls (`.ytp-play-button`, `.ytp-fullscreen-button`, `[data-jarvis-media-control=...]`) before HTML5 DOM APIs (`play()`, `pause()`, `requestFullscreen()`, `volume`, `muted`, `currentTime`, `playbackRate`).
- **`jarvis_lite/tools/browser_control/media/verification.py`**: Distinguishes real advancing playback (`PLAYBACK_VERIFIED`: `!paused && !ended && readyState >= 2 && currentTime delta >= 0.25s`) from `STATE_CHANGED_ONLY` buffering, stalled playback (`MEDIA_PROGRESS_NOT_VERIFIED`), and active ads (`MEDIA_AD_PLAYING_WAIT`).
- **`jarvis_lite/tools/browser_control/media/media_service.py`**: Thread-safe facade enforcing `[browser_media]` flags, session liveness, stale `navigation_generation` guards, cancellation polling, and exposing `start_and_verify_opened_video(...)` for future Part 3.3 `browser.play_result` integration.

## Security & Domain Boundaries
- **Player vs OS Volume**: `browser.media_set_volume`, `browser.media_mute`, `browser.media_unmute` affect only browser media elements; Phase 02 Core Audio (`audio.*`) remains independent.
- **Player Fullscreen vs OS Window**: `browser.media_enter_fullscreen` / `browser.media_exit_fullscreen` operate via browser Fullscreen API, separate from Phase 02 `windows.maximize`.
- **No Unverified Global Shortcuts**: `browser_media.allow_global_keyboard_fallback = false` and `require_verified_focus_for_shortcuts = true` are strictly enforced by `jarvis_lite/config/validator.py`.
- **Part 3.3 Prerequisite**: `browser.open_video_result` and `browser.play_result` (DOM search-result extraction and clicking) are not implemented yet because Part 3.3 is absent from the repository; Part 3.4 provides the verified playback controller hook ready for Part 3.3 integration.
