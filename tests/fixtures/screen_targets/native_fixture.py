"""Controlled Tkinter native fixture for Part 8.4 UIA targeting & window-movement tests."""

from __future__ import annotations

import tkinter as tk


def build_native_fixture_app() -> tuple[tk.Tk, dict[str, object]]:
    root = tk.Tk()
    root.title("JARVIS Part 8.4 Native Fixture")
    root.geometry("460x320+120+120")

    state: dict[str, object] = {"applied_count": 0}
    status_var = tk.StringVar(value="Applied count = 0")

    def on_apply() -> None:
        state["applied_count"] = int(state["applied_count"]) + 1
        status_var.set(f"Applied count = {state['applied_count']}")

    tk.Label(root, textvariable=status_var).pack(pady=8)
    apply_btn = tk.Button(root, text="Apply", command=on_apply)
    apply_btn.pack(pady=4)

    tk.Button(root, text="Save", command=lambda: None).pack(pady=4)
    tk.Button(root, text="Save", command=lambda: None).pack(pady=4)
    tk.Button(root, text="Disabled Button", state=tk.DISABLED).pack(pady=4)

    secret_entry = tk.Entry(root, show="*")
    secret_entry.insert(0, "synthetic-secret")
    secret_entry.pack(pady=4)
    return root, state


if __name__ == "__main__":
    app, _st = build_native_fixture_app()
    app.mainloop()
