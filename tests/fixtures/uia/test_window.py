"""Deterministic Tkinter test fixture window for Part 8.1 UIA observation verification."""

from __future__ import annotations

import tkinter as tk


def create_fixture_window() -> tk.Tk:
    """Build a harmless, self-contained Tkinter window exposing standard Windows UIA controls."""
    root = tk.Tk()
    root.title("JARVIS UIA Test Fixture")
    root.geometry("420x340+120+120")

    frame = tk.Frame(root, padx=10, pady=10)
    frame.pack(fill="both", expand=True)

    tk.Label(frame, text="JARVIS Safe Observation Fixture").pack(anchor="w")

    btn_frame = tk.Frame(frame)
    btn_frame.pack(fill="x", pady=4)
    tk.Button(btn_frame, text="Save Draft").pack(side="left", padx=4)
    tk.Button(btn_frame, text="Disabled Action", state="disabled").pack(side="left", padx=4)
    tk.Button(btn_frame, text="Submit").pack(side="left", padx=4)

    tk.Label(frame, text="Sample Note:").pack(anchor="w")
    note_entry = tk.Entry(frame)
    note_entry.insert(0, "harmless sample note text")
    note_entry.pack(fill="x", pady=2)

    tk.Label(frame, text="Password Canary:").pack(anchor="w")
    pwd_entry = tk.Entry(frame, show="*")
    pwd_entry.insert(0, "SYNTHETIC_CANARY_DO_NOT_READ_991")
    pwd_entry.pack(fill="x", pady=2)

    chk_var = tk.BooleanVar(value=True)
    tk.Checkbutton(frame, text="Enable Safe Mode", variable=chk_var).pack(anchor="w")

    rad_var = tk.StringVar(value="opt1")
    tk.Radiobutton(frame, text="Option Alpha", variable=rad_var, value="opt1").pack(anchor="w")
    tk.Radiobutton(frame, text="Option Beta", variable=rad_var, value="opt2").pack(anchor="w")

    lb = tk.Listbox(frame, height=3)
    lb.insert(1, "Item One")
    lb.insert(2, "Item Two")
    lb.pack(fill="x", pady=4)

    return root


if __name__ == "__main__":
    app = create_fixture_window()
    app.mainloop()
