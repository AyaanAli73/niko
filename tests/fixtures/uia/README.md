# Part 8.1 UIA Test Fixture

- `test_window.py`: Standard-library Tkinter window exposing buttons (enabled + disabled), a sample Entry, a masked password Entry (`show="*"`) containing a harmless synthetic canary (`SYNTHETIC_CANARY_DO_NOT_READ_991`), Checkbutton, Radiobuttons, and Listbox.
- Note: Tkinter (`Tk`/`Tcl`) exposes standard Win32 HWND/UIA controls (`BUTTON`, `EDIT`, `CHECK_BOX`, `RADIO_BUTTON`, `LIST`), though Tcl/Tk does not assign custom `AutomationId` values on every widget.
