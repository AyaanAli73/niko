"""Read-only browser automation backend, config, and safety policy inspector."""

from __future__ import annotations

import argparse
import json
import sys

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.config.paths import resolve_project_root
from jarvis_lite.tools.browser import BrowserToolService
from jarvis_lite.tools.browser_control.discovery import (
    discover_browser_backends,
    is_playwright_available,
)
from jarvis_lite.tools.browser_control.website_catalog import list_website_aliases
from jarvis_lite.tools.catalog import register_builtin_tools
from jarvis_lite.tools.registry import ToolRegistry


def collect_browser_inspection() -> dict:
    root = resolve_project_root()
    mgr = ConfigurationManager(project_root=root)
    snap = mgr.load()
    cfg = snap.config
    pw_ok, pw_reason = is_playwright_available()
    backends = discover_browser_backends(
        preferred_browser=cfg.browser.preferred_browser,
        allow_edge_fallback=cfg.browser.allow_edge_fallback,
    )
    reg = ToolRegistry()
    register_builtin_tools(reg, finalize=True)
    browser_tools = [t.tool_id for t in reg.list_tools() if t.tool_id.startswith("browser.")]
    return {
        "browser_config_enabled": bool(cfg.automation.enabled and cfg.automation.browser_enabled and cfg.browser.enabled),
        "preferred_browser": cfg.browser.preferred_browser,
        "allow_edge_fallback": cfg.browser.allow_edge_fallback,
        "allow_internet": cfg.browser.allow_internet,
        "use_dedicated_profile": cfg.browser.use_dedicated_profile,
        "profile_mode": cfg.browser.profile_mode,
        "profile_directory": cfg.browser.profile_directory,
        "allow_personal_profile": cfg.browser.allow_personal_profile,
        "allow_webbrowser_fallback": cfg.browser.allow_webbrowser_fallback,
        "playwright_ready": pw_ok,
        "playwright_message": pw_reason,
        "backends": [b.to_dict() for b in backends],
        "registered_browser_tools": browser_tools,
        "website_aliases": [{"alias": w.alias, "url": w.url} for w in list_website_aliases()],
        "note": "Read-only inspection; no browser process or Playwright worker was launched.",
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m scripts.inspect_browser",
        description="Inspect JARVIS Lite browser backends, Playwright readiness, and isolated profile policy.",
    )
    parser.add_argument("--json", action="store_true", help="Print JSON output only.")
    args = parser.parse_args(argv)

    data = collect_browser_inspection()
    if args.json:
        print(json.dumps(data, indent=2, ensure_ascii=False))
        return 0

    print("==============================================")
    print("   JARVIS LITE - BROWSER INSPECTION (PART 3.1)")
    print("==============================================")
    print(f"Browser Enabled      : {data['browser_config_enabled']}")
    print(f"Playwright Ready     : {data['playwright_ready']}")
    print(f"Preferred Browser    : {data['preferred_browser']} (edge fallback={data['allow_edge_fallback']})")
    print(f"Profile Mode         : {data['profile_mode']} ({data['profile_directory']})")
    print(f"Personal Profile Use : {data['allow_personal_profile']} (blocked)")
    print("Discovered Backends  :")
    for b in data["backends"]:
        print(f"  - {b['display_name']} [{b['channel']}]: available={b['available']}, managed={b['managed_supported']}, path={b['executable_path']}")
    print(f"Registered Tools ({len(data['registered_browser_tools'])}): {', '.join(data['registered_browser_tools'])}")
    print(f"Website Aliases  ({len(data['website_aliases'])}): {', '.join(w['alias'] for w in data['website_aliases'])}")
    print("==============================================")
    return 0


if __name__ == "__main__":
    _unused = BrowserToolService
    sys.exit(main())
