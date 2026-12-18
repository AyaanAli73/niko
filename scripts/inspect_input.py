"""Read-only developer CLI for inspecting input automation readiness, cursor, monitors, and capabilities."""

from __future__ import annotations

import argparse
import ctypes
import json
import platform
import sys
from typing import Any

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.tools.input_control.coordinates import point_in_monitors
from jarvis_lite.tools.input_control.shortcuts import (
    APPROVED_SHORTCUTS,
    KEY_CATALOG,
    PROHIBITED_SHORTCUTS,
)
from jarvis_lite.tools.input_control.target_guard import (
    TERMINAL_PROCESS_NAMES,
    TERMINAL_WINDOW_CLASSES,
)
from jarvis_lite.tools.window_management.monitors import MonitorDiscoveryService
from jarvis_lite.tools.windows_native.hotkey_api import ALLOWED_HOTKEYS, HotkeyListener
from jarvis_lite.tools.windows_native.input_api import INPUT, win32_input_api


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m scripts.inspect_input",
        description="Inspect native Win32 input backend, cursor position, monitors, and safety policies (read-only).",
    )
    parser.add_argument("--position", action="store_true", help="Show current cursor coordinates.")
    parser.add_argument("--monitors", action="store_true", help="Show connected monitor geometries.")
    parser.add_argument("--backend", action="store_true", help="Show Win32 SendInput & hotkey readiness.")
    parser.add_argument("--capabilities", action="store_true", help="Show allowlisted keys, shortcuts, and guards.")
    parser.add_argument("--json", action="store_true", help="Output machine-readable JSON.")
    return parser


def collect_input_inspection() -> dict[str, Any]:
    cfg = ConfigurationManager().load().config
    ic = cfg.input_control
    monitors = MonitorDiscoveryService().list_monitors()
    cursor = win32_input_api.get_cursor_pos() if win32_input_api.is_available() else None
    active_mon = point_in_monitors(cursor[0], cursor[1], monitors) if cursor else None

    return {
        "platform": platform.system(),
        "cursor_position": {"x": cursor[0], "y": cursor[1], "monitor_id": active_mon.monitor_id if active_mon else None}
        if cursor
        else None,
        "monitors": [m.to_dict() for m in monitors],
        "backend": {
            "configured_backend": ic.backend,
            "automation_enabled": cfg.automation.enabled,
            "keyboard_mouse_enabled": cfg.automation.keyboard_mouse_enabled,
            "input_control_enabled": ic.enabled,
            "mouse_enabled": ic.mouse_enabled,
            "keyboard_enabled": ic.keyboard_enabled,
            "unicode_typing_enabled": ic.unicode_typing_enabled,
            "win32_sendinput_available": win32_input_api.is_available(),
            "input_struct_bytes": ctypes.sizeof(INPUT),
            "hotkey_api_available": HotkeyListener.is_available(),
            "emergency_stop_hotkey": ic.emergency_stop_hotkey,
            "mouse_corner_failsafe_enabled": ic.mouse_corner_failsafe_enabled,
        },
        "capabilities": {
            "single_keys_count": len(KEY_CATALOG),
            "approved_shortcuts": sorted(APPROVED_SHORTCUTS.keys()),
            "prohibited_shortcuts_blocked": sorted(PROHIBITED_SHORTCUTS),
            "allowed_emergency_hotkeys": sorted(ALLOWED_HOTKEYS.keys()),
            "blocked_terminal_processes": sorted(TERMINAL_PROCESS_NAMES),
            "blocked_terminal_classes": sorted(TERMINAL_WINDOW_CLASSES),
            "bounds": {
                "max_text_length": ic.max_text_length,
                "max_click_count": ic.max_click_count,
                "max_key_repeat_count": ic.max_key_repeat_count,
                "allow_cross_window_drag": ic.allow_cross_window_drag,
                "allow_protected_targets": ic.allow_protected_targets,
                "allow_terminal_typing": ic.allow_terminal_typing,
                "log_typed_text": ic.log_typed_text,
            },
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return int(exc.code) if isinstance(exc.code, int) and exc.code == 0 else 2

    if platform.system() != "Windows":
        print("Error: Native Windows input inspection is only supported on Windows.", file=sys.stderr)
        return 1

    show_all = not (args.position or args.monitors or args.backend or args.capabilities)
    full = collect_input_inspection()
    selected: dict[str, Any] = {}
    if show_all or args.position:
        selected["cursor_position"] = full["cursor_position"]
    if show_all or args.monitors:
        selected["monitors"] = full["monitors"]
    if show_all or args.backend:
        selected["backend"] = full["backend"]
    if show_all or args.capabilities:
        selected["capabilities"] = full["capabilities"]

    if args.json:
        print(json.dumps(selected, indent=2, ensure_ascii=False))
        return 0

    if "cursor_position" in selected:
        cp = selected["cursor_position"]
        if cp:
            print(f"Cursor Position: X={cp['x']}, Y={cp['y']} (Monitor {cp['monitor_id']})")
        else:
            print("Cursor Position: unavailable")

    if "monitors" in selected:
        print(f"\nMonitors ({len(selected['monitors'])}):")
        for m in selected["monitors"]:
            b = m["bounds"]
            wa = m["work_area"]
            prim = " [PRIMARY]" if m["is_primary"] else ""
            print(
                f"  {m['monitor_id']}: {b['width']}x{b['height']} "
                f"origin=({b['left']},{b['top']}) work_area=({wa['left']},{wa['top']},{wa['width']}x{wa['height']}) "
                f"DPI={m['dpi_x']}{prim}"
            )

    if "backend" in selected:
        bk = selected["backend"]
        print("\nInput Backend:")
        for k, v in bk.items():
            print(f"  {k}: {v}")

    if "capabilities" in selected:
        cap = selected["capabilities"]
        print("\nCapabilities & Guardrails:")
        print(f"  Supported single keys: {cap['single_keys_count']}")
        print(f"  Approved shortcuts ({len(cap['approved_shortcuts'])}): {', '.join(cap['approved_shortcuts'])}")
        print(f"  Blocked terminal processes: {', '.join(cap['blocked_terminal_processes'])}")
        print(f"  Emergency hotkeys allowed: {', '.join(cap['allowed_emergency_hotkeys'])}")
        print(f"  Bounds: {cap['bounds']}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
