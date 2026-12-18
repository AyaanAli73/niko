# JARVIS Lite — Unicode GUI Typing Reference (Phase 04, Part 4.3)

## 1. Scope & Safety Design
`GuiTypingService` (`jarvis_lite/tools/text_control/typing_service.py`) exposes `text.type` and `text.inspect_target` for typing English, Hindi (Devanagari), Hinglish, and astral Unicode/emoji into verified GUI editor controls—completely separate from local file editing (`files.*`).

## 2. Target Guard & Control Classification (`target_guard.py`)
Before injecting any keystroke, `GuiTextTargetGuard`:
1. Resolves the target application window via `WindowTargetResolver` / `InputTargetGuard`, verifying foreground identity and rejecting protected OS processes.
2. Blocks terminal/shell hosts (`cmd`, `powershell`, `pwsh`, `windows_terminal`, `Terminal` classes) unless `allow_terminal_typing = true` (forbidden by validator).
3. Inspects the active focused HWND via `GetGUIThreadInfo`, window class (`GetClassNameW`), password mask style (`GWL_STYLE & ES_PASSWORD`), and text selection (`EM_GETSEL`).
4. Blocks password fields (`ES_PASSWORD` or auth-related titles) unless `allow_sensitive_field_typing = true` (forbidden by validator).
5. Blocks non-editor VS Code surfaces (Terminal, Command Palette, Chat, Settings, Extensions) inferred from active title while permitting open editor tabs (`Chrome_RenderWidgetHostHWND`).
6. Refuses typing across active selected text (`EM_GETSEL` start != end -> `TEXT_SELECTION_UNCERTAIN`) unless `allow_replace_selection = true`.
7. Blocks literal multiline (`\n`) typing on single-line controls (`TEXT_TARGET_UNSUPPORTED`).

## 3. Surrogate-Safe UTF-16 & Multiline Execution (`unicode_insertion.py`)
- Input strings are validated strictly (`UNICODE_INPUT_UNSUPPORTED` for lone surrogates or invalid code points) and capped at `[text_gui].max_characters` (`2000`).
- Each line is encoded to UTF-16 LE code units and partitioned via `chunk_utf16_units_safely`, ensuring high (`0xD800..0xDBFF`) + low (`0xDC00..0xDFFF`) surrogate pairs are never split across `SendInput` batches.
- Line breaks submit explicit `VK_RETURN` press/release events cleanly.
- Focus (`GetForegroundWindow` + window identity), cooperative cancellation tokens, and monotonic deadlines are rechecked before each batch; focus loss aborts remaining batches immediately with `TEXT_TARGET_FOCUS_LOST`.

## 4. Verification Semantics (`verification.py`)
- Plain Win32 `SendInput` returns **`TEXT_INPUT_SUBMITTED_UNVERIFIED`** (`actual_inserted_text_verified = false`) when readback cannot confirm inserted characters.
- **`TEXT_INSERTION_VERIFIED`** is reported **only** when `allow_readback_verification = true` and a live control readback confirms the intended string (`document_saved` always remains `false`, respecting `allow_automatic_save = false`).
