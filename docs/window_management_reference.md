# Window Management Reference (Phase 02, Part 2.2)

## Supported Operations
- **`windows.list`**: `windows`, `list windows`, `running windows`, `kaun kaun si windows open hain` (flags: `--visible`, `--minimized`, `--maximized`, `--app`). Assigns temporary session-bound IDs `W1`, `W2`... (45s TTL).
- **`windows.active`**: `active window`, `current window`, `abhi kaunsa app active hai`.
- **`windows.focus`**: `focus <app|W1>`, `switch to <app>`, `<app> saamne lao`, `<app> par switch karo`, `क्रोम सामने लाओ`.
- **`windows.minimize`**: `minimize <app|W1>`, `<app> minimize karo`, `<app> chhota karo`, `क्रोम मिनिमाइज़ करो`.
- **`windows.maximize`**: `maximize <app|W1>`, `<app> maximize karo`, `<app> bada kar do`, `नोटपैड मैक्सिमाइज़ करो`.
- **`windows.restore`**: `restore <app|W1>`, `<app> normal karo`, `<app> restore karo`.
- **`windows.move`**: `move <app|W1> to <x> <y>`.
- **`windows.resize`**: `resize <app|W1> <width> <height>`, `<app> ka size <w> by <h> karo`.
- **`windows.place`**: `snap <app|W1> <left|right|center>`, `center <app>`, `<app> left side mein rakho`, `<app> right side mein rakho`.
- **`windows.move_to_monitor`**: `move <app|W1> to monitor <1|2|primary>`, `<app> second monitor par le jao`.
- **`windows.close`**: `close <app|W1>`, `<app> band karo`, `<app> close kar do` — requires single-use `yes`/`no` confirmation (`WM_CLOSE` only, never `kill()`/`TerminateProcess`).
- **`monitors.list`**: `monitors`, `list monitors`.

All mutating operations support `--dry-run`.

## Limitations
- Windows restricts `SetForegroundWindow` under certain focus-stealing conditions; when denied, JARVIS reports `ACTION_REQUESTED_UNVERIFIED` honestly.
- Mixed-DPI coordinate scaling uses Win32 virtual screen coordinates (`tolerance_px = 24`).
- Forceful process termination and protected system/UAC surfaces are prohibited.
