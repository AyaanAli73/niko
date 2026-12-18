"""Opt-in live Windows Unicode GUI typing smoke test inside a disposable Tkinter window."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


def run_unicode_typing_smoke(*, run_live: bool = False) -> dict[str, Any]:
    env_flag = os.environ.get("JARVIS_RUN_UNICODE_TYPING_SMOKE", "").strip() == "1"
    if not (run_live or env_flag):
        return {
            "status": "SKIPPED_OPT_IN_REQUIRED",
            "message": "Pass --run-live or set JARVIS_RUN_UNICODE_TYPING_SMOKE=1 to run interactive SendInput smoke test inside a disposable Tkinter Text box.",
        }

    import tkinter as tk

    from jarvis_lite.tools.text_control.unicode_insertion import (
        prepare_unicode_lines,
        submit_unicode_batches,
    )

    root = tk.Tk()
    root.title("JARVIS Lite Unicode Typing Smoke Window")
    root.geometry("420x200+120+120")
    box = tk.Text(root, width=48, height=8)
    box.pack(padx=12, pady=12)
    root.update_idletasks()
    root.lift()
    root.focus_force()
    box.focus_set()
    root.update()

    sample = "नमस्ते दुनिया — Unicode 😀 OK\nLine 2"
    lines = prepare_unicode_lines(sample, max_characters=2000, allow_multiline=True)
    import time

    batch_res = submit_unicode_batches(
        lines=lines,
        chunk_characters=32,
        typing_delay_ms=10,
        deadline_monotonic=time.monotonic() + 5.0,
        focus_ok_fn=lambda: True,
    )
    root.update()
    observed = box.get("1.0", "end-1c")
    root.destroy()

    return {
        "status": "OK" if sample in observed or observed == sample else "UNVERIFIED",
        "expected": sample,
        "observed": observed,
        "exact_match": observed == sample,
        "submitted_code_points": batch_res["code_points_submitted"],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Opt-in live Windows GUI Unicode typing smoke check.")
    parser.add_argument("--run-live", action="store_true", help="Open disposable Tkinter window and inject live SendInput events.")
    parser.add_argument("--json", action="store_true", help="Emit JSON output.")
    args = parser.parse_args(argv)
    rep = run_unicode_typing_smoke(run_live=args.run_live)
    if args.json:
        print(json.dumps(rep, indent=2, ensure_ascii=False))
    else:
        print(rep)
    return 0 if rep["status"] in {"OK", "SKIPPED_OPT_IN_REQUIRED"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
