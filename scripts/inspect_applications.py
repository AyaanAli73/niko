"""Read-only developer CLI for inspecting registered and installed Windows applications."""

from __future__ import annotations

import argparse
import json
import sys
from typing import Any

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.tools.apps import ApplicationToolService


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m scripts.inspect_applications",
        description="Inspect JARVIS Lite supported and locally discovered Windows applications (read-only).",
    )
    parser.add_argument("--list-supported", action="store_true", help="List all registered applications.")
    parser.add_argument("--list-available", action="store_true", help="List locally installed applications.")
    parser.add_argument("--app", type=str, default=None, help="Inspect a specific app ID or alias.")
    parser.add_argument("--refresh", action="store_true", help="Force refresh of discovery cache.")
    parser.add_argument("--json", action="store_true", help="Output machine-readable JSON only.")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return int(exc.code) if isinstance(exc.code, int) and exc.code == 0 else 2

    cfg = ConfigurationManager().load().config
    svc = ApplicationToolService(
        preferred_browser=cfg.applications.preferred_browser,
        cache_enabled=cfg.applications.discovery_cache_enabled,
        cache_ttl_seconds=cfg.applications.discovery_cache_ttl_seconds,
    )

    if args.app:
        info = svc.status(args.app, force_refresh=args.refresh)
        if args.json:
            print(json.dumps(info, indent=2, ensure_ascii=False))
        else:
            if not info.get("found"):
                print(f"[NOT FOUND] {info.get('message')}")
                return 1
            print(f"Application : {info['display_name']} ({info['app_id']})")
            print(f"Availability: {info['availability']}")
            print(f"Discovery   : {info['discovery_source']}")
            print(f"Launch      : {info['launch_method']}")
            print(f"Running     : {info['running']} (PIDs: {info['running_pids']})")
            print(f"Windows     : {info['visible_window_count']}")
        return 0 if info.get("found") else 1

    if args.list_available:
        items = svc.list_available(force_refresh=args.refresh)
        payload: list[dict[str, Any]] = [
            {
                "app_id": d.app_id,
                "display_name": d.display_name,
                "category": d.category.value,
                "discovery": disc.to_dict(),
            }
            for d, disc in items
        ]
        if args.json:
            print(json.dumps(payload, indent=2, ensure_ascii=False))
        else:
            print(f"Installed Supported Applications ({len(payload)}):")
            for item in payload:
                print(
                    f"  {item['app_id']:<18} [{item['category']:<14}] "
                    f"{item['discovery']['discovery_source']} ({item['discovery']['launch_method']})"
                )
        return 0

    # Default or --list-supported
    supported = svc.list_supported()
    if args.json:
        print(json.dumps([d.to_dict() for d in supported], indent=2, ensure_ascii=False))
    else:
        print(f"Registered Supported Applications ({len(supported)}):")
        for d in supported:
            print(
                f"  {d.app_id:<18} [{d.category.value:<14}] "
                f"aliases: {', '.join(d.aliases[:3])}"
            )
    return 0


if __name__ == "__main__":
    sys.exit(main())
