"""Isolated Tkinter desktop automation sandbox utility for controlled testing."""

from __future__ import annotations

import argparse
import os
import platform
import time
import tkinter as tk
import uuid
from dataclasses import asdict, dataclass
from typing import Any

import psutil


@dataclass(frozen=True)
class SandboxIdentity:
    """Strong identity binding beyond window title to prevent title spoofing."""

    session_nonce: str
    pid: int
    process_create_time: float
    native_hwnd: int
    title: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class AutomationSandboxWindow:
    """Disposable test-owned window exposing editor, click counter, scroll, drag, and stop state."""

    EXPECTED_SAMPLES = (
        "Hello JARVIS Lite",
        "नमस्ते दुनिया",
        "Hello sir, JARVIS ready hai.",
        "Test: 123 @ # % &",
    )

    def __init__(self, *, session_nonce: str | None = None) -> None:
        self.session_nonce = session_nonce or uuid.uuid4().hex[:12]
        self.root = tk.Tk()
        self.root.title(f"JARVIS Lite Automation Sandbox [{self.session_nonce}]")
        self.root.geometry("640x520+180+140")

        self.click_count = 0
        self.scroll_events = 0
        self.drag_positions: list[tuple[int, int]] = []
        self.key_events: list[str] = []
        self.stopped = False

        warn = tk.Label(
            self.root,
            text="TESTING SANDBOX ONLY — Real desktop input requires explicit authorization",
            fg="#8B0000",
            font=("Segoe UI", 10, "bold"),
        )
        warn.pack(pady=4)

        self.status_var = tk.StringVar(value=f"Nonce={self.session_nonce} | PID={os.getpid()} | Clicks=0")
        tk.Label(self.root, textvariable=self.status_var).pack(pady=2)

        self.text_box = tk.Text(self.root, width=68, height=6, font=("Segoe UI", 11))
        self.text_box.pack(padx=10, pady=4)
        self.text_box.bind("<KeyPress>", self._on_key)

        btn_frame = tk.Frame(self.root)
        btn_frame.pack(pady=4)
        self.action_btn = tk.Button(btn_frame, text="Test Click Target", command=self._on_click, width=18)
        self.action_btn.pack(side="left", padx=6)
        tk.Button(btn_frame, text="Stop", command=self._on_stop, width=10, bg="#B22222", fg="white").pack(side="left", padx=6)
        tk.Button(btn_frame, text="Reset", command=self.reset, width=10).pack(side="left", padx=6)

        self.listbox = tk.Listbox(self.root, height=4, width=68)
        for i in range(1, 25):
            self.listbox.insert("end", f"Scrollable Sandbox Item {i}")
        self.listbox.pack(padx=10, pady=4)
        self.listbox.bind("<MouseWheel>", self._on_scroll)

        self.drag_canvas = tk.Canvas(self.root, width=560, height=110, bg="#F4F6F8", highlightthickness=1)
        self.drag_canvas.pack(padx=10, pady=4)
        self.drag_marker = self.drag_canvas.create_oval(20, 40, 50, 70, fill="#1E88E5")
        self.drag_canvas.bind("<B1-Motion>", self._on_drag)

        proc = psutil.Process(os.getpid())
        self.root.update_idletasks()
        self.identity = SandboxIdentity(
            session_nonce=self.session_nonce,
            pid=os.getpid(),
            process_create_time=float(proc.create_time()),
            native_hwnd=int(self.root.winfo_id()),
            title=self.root.title(),
        )

    def _refresh_status(self) -> None:
        self.status_var.set(
            f"Nonce={self.session_nonce} | PID={os.getpid()} | Clicks={self.click_count} | "
            f"Scrolls={self.scroll_events} | Keys={len(self.key_events)} | Stopped={self.stopped}"
        )

    def _on_click(self) -> None:
        self.click_count += 1
        self._refresh_status()

    def _on_scroll(self, _event: tk.Event) -> None:
        self.scroll_events += 1
        self._refresh_status()

    def _on_drag(self, event: tk.Event) -> None:
        self.drag_positions.append((int(event.x), int(event.y)))
        x = max(15, min(545, int(event.x)))
        y = max(15, min(95, int(event.y)))
        self.drag_canvas.coords(self.drag_marker, x - 15, y - 15, x + 15, y + 15)
        self._refresh_status()

    def _on_key(self, event: tk.Event) -> None:
        self.key_events.append(str(event.keysym))
        self._refresh_status()

    def _on_stop(self) -> None:
        self.stopped = True
        self._refresh_status()

    def get_editor_text(self) -> str:
        return self.text_box.get("1.0", "end-1c")

    def reset(self) -> None:
        self.click_count = 0
        self.scroll_events = 0
        self.drag_positions.clear()
        self.key_events.clear()
        self.stopped = False
        self.text_box.delete("1.0", "end")
        self.drag_canvas.coords(self.drag_marker, 20, 40, 50, 70)
        self._refresh_status()

    def close(self) -> None:
        try:
            self.root.destroy()
        except Exception:  # noqa: BLE001
            pass


def run_sandbox_dry_check() -> dict[str, Any]:
    """Instantiate the isolated sandbox cleanly and verify geometry & identity without real input."""
    t0 = time.perf_counter()
    box = AutomationSandboxWindow()
    try:
        box.root.update()
        # Verify internal widget reset and read-back contracts locally
        box.text_box.insert("1.0", box.EXPECTED_SAMPLES[1])
        observed = box.get_editor_text()
        matches = observed == box.EXPECTED_SAMPLES[1]
        box.reset()
        return {
            "passed": matches and box.get_editor_text() == "",
            "platform": platform.system(),
            "identity": box.identity.to_dict(),
            "unicode_roundtrip_verified": matches,
            "duration_ms": round((time.perf_counter() - t0) * 1000.0, 2),
        }
    finally:
        box.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="JARVIS Lite Phase 02 Automation Testing Sandbox.")
    parser.add_argument("--dry-run", action="store_true", help="Run non-mutating identity & widget self-check and exit.")
    args = parser.parse_args(argv)
    if args.dry_run:
        res = run_sandbox_dry_check()
        print(f"Sandbox dry-check passed={res['passed']} hwnd={res['identity']['native_hwnd']} pid={res['identity']['pid']}")
        return 0 if res["passed"] else 1

    box = AutomationSandboxWindow()
    try:
        box.root.mainloop()
    finally:
        box.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
