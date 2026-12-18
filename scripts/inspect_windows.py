"""Read-only developer CLI for inspecting desktop windows, active window, and monitors."""

from __future__ import annotations

import argparse
import json
import platform
import sys

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.tools.windows import WindowToolService


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m scripts.inspect_windows",
        description="Inspect manageable desktop windows, foreground window, and monitors (read-only).",
    )
    parser.add_argument("--active", action="store_true", help="Show current foreground window.")
    parser.add_argument("--app", type=str, default=None, help="Filter windows by app alias/ID.")
    parser.add_argument("--monitors", action="store_true", help="List connected display monitors.")
    parser.add_argument("--minimized", action="store_true", help="Show only minimized windows.")
    parser.add_argument("--json", action="store_true", help="Output machine-readable JSON only.")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return int(exc.code) if isinstance(exc.code, int) and exc.code == 0 else 2

    if platform.system() != "Windows":
        print("Error: Window inspection is only supported on Windows.", file=sys.stderr)
        return 1

    cfg = ConfigurationManager().load().config
    svc = WindowToolService(
        preferred_browser=cfg.applications.preferred_browser,
        selection_ttl_seconds=float(cfg.window_management.selection_timeout_seconds),
        confirmation_ttl_seconds=float(cfg.window_management.confirmation_timeout_seconds),
    )

    if args.monitors:
        mons = svc.list_monitors()
        if args.json:
            print(json.dumps([m.to_dict() for m in mons], indent=2))
        else:
            print(f"Connected Monitors ({len(mons)}):")
            for m in mons:
                prim = " [PRIMARY]" if m.is_primary else ""
                print(
                    f"  {m.monitor_id} | {m.bounds.width}x{m.bounds.height} | "
                    f"WorkArea=({m.work_area.left},{m.work_area.top},{m.work_area.width}x{m.work_area.height}) | "
                    f"DPI={m.dpi_x}{prim}"
                )
        return 0

    if args.active:
        win = svc.active()
        if args.json:
            print(json.dumps(win.to_dict(include_title=False) if win else None, indent=2))
        else:
            if win is None:
                print("No foreground window detected.")
            else:
                print(
                    f"Foreground: {win.app_display_name} ({win.app_id or 'unknown'}) | "
                    f"State={win.state.value} | Monitor={win.monitor_id} | Manageable={win.manageable}"
                )
        return 0

    wins = svc.list(app=args.app, only_minimized=args.minimized)
    manageable = [w for w in wins if w.manageable]
    if args.json:
        print(json.dumps([w.to_dict(include_title=False) for w in manageable], indent=2))
    else:
        print(f"Manageable Open Windows ({len(manageable)}):")
        for w in manageable:
            fg = " [ACTIVE]" if w.foreground else ""
            print(
                f"  {w.window_id:<4} | {w.app_display_name:<20} | {w.state.value:<9} | "
                f"{w.monitor_id or '?'}{fg}"
            )
    return 0


if __name__ == "__main__":
    sys.exit(main())
