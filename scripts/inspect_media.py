"""Non-destructive diagnostic inspector for Part 3.4 browser media, tab, and history tooling."""

from __future__ import annotations

import argparse
import json
from typing import Any

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.config.paths import resolve_project_root
from jarvis_lite.tools.browser_control.discovery import (
    discover_browser_backends,
    is_playwright_available,
)
from jarvis_lite.tools.catalog import register_builtin_tools
from jarvis_lite.tools.registry import ToolRegistry


def collect_media_diagnostics() -> dict[str, Any]:
    root = resolve_project_root()
    mgr = ConfigurationManager(project_root=root)
    snap = mgr.load()
    cfg = snap.config
    pw_ok, pw_reason = is_playwright_available()
    backends = [b.to_dict() for b in discover_browser_backends(preferred_browser=cfg.browser.preferred_browser)]
    reg = ToolRegistry()
    register_builtin_tools(reg, finalize=True)
    media_tools = [
        t.tool_id
        for t in reg.list_tools()
        if t.tool_id.startswith("browser.media_")
        or t.tool_id.startswith("browser.tabs_")
        or t.tool_id in {"browser.back", "browser.forward", "browser.reload"}
    ]
    return {
        "schema_version": "1.0",
        "part": "Phase 03, Part 3.4 — Media and Browser Tabs",
        "playwright_ready": pw_ok,
        "playwright_reason": pw_reason,
        "backends": backends,
        "browser_media_config": {
            "enabled": cfg.browser_media.enabled,
            "prefer_youtube_adapter": cfg.browser_media.prefer_youtube_adapter,
            "allow_html5_fallback": cfg.browser_media.allow_html5_fallback,
            "allow_global_keyboard_fallback": cfg.browser_media.allow_global_keyboard_fallback,
            "playback_verification_window_ms": cfg.browser_media.playback_verification_window_ms,
            "min_progress_delta_seconds": cfg.browser_media.min_progress_delta_seconds,
        },
        "browser_tabs_config": {
            "enabled": cfg.browser_tabs.enabled,
            "max_managed_tabs": cfg.browser_tabs.max_managed_tabs,
            "popup_policy": cfg.browser_tabs.popup_policy,
            "require_close_confirmation": cfg.browser_tabs.require_close_confirmation,
            "allow_close_last_tab": cfg.browser_tabs.allow_close_last_tab,
            "allow_unmanaged_tab_control": cfg.browser_tabs.allow_unmanaged_tab_control,
        },
        "registered_part3_4_tools": sorted(media_tools),
        "part3_3_prerequisite": {
            "dom_result_tools_present": reg.contains("browser.play_result"),
            "note": (
                "Part 3.3 (browser.open_video_result / browser.play_result DOM selection) is not yet implemented; "
                "BrowserMediaService.start_and_verify_opened_video provides the Part 3.4 integration hook."
            ),
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Inspect JARVIS Lite browser media & tab readiness.")
    parser.add_argument("--json", action="store_true", help="Output structured JSON diagnostics.")
    args = parser.parse_args(argv)
    report = collect_media_diagnostics()
    if args.json:
        print(json.dumps(report, indent=2))
        return 0
    print("JARVIS Lite — Part 3.4 Browser Media & Tabs Diagnostics")
    print(f"Playwright Ready: {report['playwright_ready']} ({report['playwright_reason'] or 'ok'})")
    print(f"[browser_media] enabled={report['browser_media_config']['enabled']}, global_hotkey_fallback={report['browser_media_config']['allow_global_keyboard_fallback']}")
    print(f"[browser_tabs] enabled={report['browser_tabs_config']['enabled']}, max_tabs={report['browser_tabs_config']['max_managed_tabs']}, close_confirm={report['browser_tabs_config']['require_close_confirmation']}")
    print(f"Registered Part 3.4 Tools ({len(report['registered_part3_4_tools'])}): {', '.join(report['registered_part3_4_tools'])}")
    print(f"Part 3.3 Prerequisite: browser.play_result present={report['part3_3_prerequisite']['dom_result_tools_present']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
