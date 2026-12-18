"""Controlled opt-in Windows smoke test for mouse and keyboard automation inside an isolated Tkinter window."""

from __future__ import annotations

import argparse
import platform
import tkinter as tk
from dataclasses import dataclass

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.tools.input_control.coordinates import validate_desktop_point
from jarvis_lite.tools.input_control.factory import create_default_input_executor
from jarvis_lite.tools.input_control.input_state import InputStateTracker
from jarvis_lite.tools.input_control.models import (
    InputActionRequest,
    InputActionStatus,
    InputOperation,
)
from jarvis_lite.tools.input_control.unicode_input import validate_and_encode_text
from jarvis_lite.tools.window_management.monitors import MonitorDiscoveryService
from jarvis_lite.tools.windows_native.input_api import win32_input_api


@dataclass
class SmokeOutcome:
    passed: bool
    message: str
    typed_observed: str = ""
    cursor_verified: bool = False


def run_controlled_smoke(*, dry_run: bool = False) -> SmokeOutcome:
    """Run controlled mouse move + English/Hindi/Hinglish Unicode typing inside a dedicated Tkinter box."""
    if platform.system() != "Windows":
        return SmokeOutcome(passed=False, message="Smoke test only runs on Windows.")

    cfg = ConfigurationManager().load().config
    monitors = MonitorDiscoveryService()
    mon_list = monitors.list_monitors()
    if not mon_list:
        return SmokeOutcome(passed=False, message="No active monitors detected.")

    root = tk.Tk()
    root.title("JARVIS Lite Input Smoke Window")
    root.geometry("460x180+260+220")
    text_box = tk.Text(root, width=50, height=5, font=("Segoe UI", 12))
    text_box.pack(padx=12, pady=12)
    root.update_idletasks()
    root.deiconify()
    root.lift()
    root.focus_force()
    text_box.focus_set()
    root.update()

    try:
        sample = "Hello JARVIS नमस्ते"
        payload = validate_and_encode_text(sample, max_length=cfg.input_control.max_text_length)
        dest_x = min(mon_list[0].work_area.right - 80, max(mon_list[0].work_area.left + 80, 420))
        dest_y = min(mon_list[0].work_area.bottom - 80, max(mon_list[0].work_area.top + 80, 310))
        validate_desktop_point(dest_x, dest_y, mon_list, failsafe_enabled=True)

        if dry_run:
            return SmokeOutcome(
                passed=True,
                message=(
                    f"Dry-run validated move to ({dest_x}, {dest_y}) and "
                    f"{payload.utf16_unit_count} UTF-16 Unicode units without mutating desktop."
                ),
                cursor_verified=False,
            )

        executor = create_default_input_executor(config=cfg)
        mouse = executor._mouse
        state = InputStateTracker(active_operation_id="smoke")

        orig_pos = win32_input_api.get_cursor_pos()
        mv_res = mouse.execute(
            InputActionRequest(
                operation=InputOperation.MOUSE_MOVE,
                arguments={"x": dest_x, "y": dest_y},
                duration_seconds=0.1,
            ),
            state,
        )
        root.update()

        # Verify Unicode SendInput directly on the foreground smoke window
        win32_input_api.send_unicode_units(payload.utf16_units)
        for _ in range(10):
            root.update()

        observed_text = text_box.get("1.0", "end-1c").strip()
        if orig_pos is not None:
            win32_input_api.set_cursor_pos(orig_pos[0], orig_pos[1])

        cursor_ok = mv_res.status == InputActionStatus.SUCCESS_VERIFIED
        text_ok = observed_text == sample
        return SmokeOutcome(
            passed=cursor_ok and text_ok,
            message=(
                f"Smoke check cursor_ok={cursor_ok}, unicode_delivery_ok={text_ok}, "
                f"observed_chars={len(observed_text)}"
            ),
            typed_observed=observed_text,
            cursor_verified=cursor_ok,
        )
    finally:
        try:
            root.destroy()
        except Exception:  # noqa: BLE001
            pass


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Opt-in isolated Windows input smoke test.")
    parser.add_argument("--dry-run", action="store_true", help="Validate smoke geometry & encoding only.")
    args = parser.parse_args(argv)
    outcome = run_controlled_smoke(dry_run=args.dry_run)
    print(outcome.message)
    return 0 if outcome.passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
