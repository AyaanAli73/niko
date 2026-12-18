"""Win32 focused-control, VS Code surface, terminal, and sensitive-field guard."""

from __future__ import annotations

import ctypes
import platform
from collections.abc import Callable
from dataclasses import dataclass

from jarvis_lite.tools.file_control.editing.errors import TextControlError
from jarvis_lite.tools.input_control.errors import InputTargetError
from jarvis_lite.tools.input_control.target_guard import (
    TERMINAL_PROCESS_NAMES,
    TERMINAL_WINDOW_CLASSES,
    InputTargetGuard,
)
from jarvis_lite.tools.text_control.models import (
    GuiTargetClassification,
    GuiTargetInspection,
)
from jarvis_lite.tools.window_management.models import WindowInfo
from jarvis_lite.tools.window_management.resolver import WindowTargetResolver
from jarvis_lite.tools.windows_native.window_api import win32_window_api

_MULTILINE_CONTROL_CLASSES = frozenset(
    {
        "Edit",
        "RichEditD2DPT",
        "RICHEDIT50W",
        "RICHEDIT60W",
        "NotepadTextBox",
        "Scintilla",
        "TkChild",
    }
)
_VSCODE_EDITOR_CLASSES = frozenset({"Chrome_RenderWidgetHostHWND"})
_SENSITIVE_TITLE_HINTS = (
    "password",
    "passphrase",
    "credential",
    "sign in",
    "signin",
    "log in",
    "login",
    "authentication",
    "uac",
    "bank",
    "payment",
    "checkout",
    "run as administrator",
)
_VSCODE_UNSAFE_TITLE_HINTS = (
    "terminal",
    "powershell",
    "cmd",
    "command palette",
    "settings",
    "extensions",
    "chat",
    "accounts",
    "welcome",
)

ES_PASSWORD = 0x0020
GWL_STYLE = -16
EM_GETSEL = 0x00B0


@dataclass(frozen=True)
class FocusedControlDetails:
    focused_hwnd: int | None
    control_class: str | None
    is_password_style: bool
    has_selection: bool


def _default_focus_inspector(target_hwnd: int) -> FocusedControlDetails:
    """Inspect focused HWND, window class, ES_PASSWORD style, and EM_GETSEL on Windows."""
    if platform.system() != "Windows":
        return FocusedControlDetails(None, None, False, False)
    try:
        import ctypes.wintypes as wintypes

        class _GUITHREADINFO(ctypes.Structure):
            _fields_ = [
                ("cbSize", wintypes.DWORD),
                ("flags", wintypes.DWORD),
                ("hwndActive", wintypes.HWND),
                ("hwndFocus", wintypes.HWND),
                ("hwndCapture", wintypes.HWND),
                ("hwndMenuOwner", wintypes.HWND),
                ("hwndMoveSize", wintypes.HWND),
                ("hwndCaret", wintypes.HWND),
                ("rcCaret", wintypes.RECT),
            ]

        u32 = ctypes.windll.user32
        tid = int(u32.GetWindowThreadProcessId(wintypes.HWND(target_hwnd), None))
        if not tid:
            return FocusedControlDetails(None, None, False, False)
        gti = _GUITHREADINFO()
        gti.cbSize = ctypes.sizeof(_GUITHREADINFO)
        if not u32.GetGUIThreadInfo(tid, ctypes.byref(gti)):
            return FocusedControlDetails(None, None, False, False)

        f_hwnd = int(gti.hwndFocus or 0)
        if not f_hwnd:
            return FocusedControlDetails(None, None, False, False)

        buf = ctypes.create_unicode_buffer(128)
        u32.GetClassNameW(wintypes.HWND(f_hwnd), buf, 128)
        cls_name = buf.value or ""
        style = int(u32.GetWindowLongW(wintypes.HWND(f_hwnd), GWL_STYLE))
        is_pwd = bool(style & ES_PASSWORD)

        has_sel = False
        if cls_name in {"Edit", "RichEditD2DPT", "RICHEDIT50W", "RICHEDIT60W"}:
            start_pos = wintypes.DWORD(0)
            end_pos = wintypes.DWORD(0)
            u32.SendMessageW(
                wintypes.HWND(f_hwnd),
                EM_GETSEL,
                ctypes.byref(start_pos),
                ctypes.byref(end_pos),
            )
            has_sel = int(end_pos.value) != int(start_pos.value)

        return FocusedControlDetails(
            focused_hwnd=f_hwnd,
            control_class=cls_name,
            is_password_style=is_pwd,
            has_selection=has_sel,
        )
    except (AttributeError, OSError):
        return FocusedControlDetails(None, None, False, False)


class GuiTextTargetGuard:
    """Combines Phase 02 InputTargetGuard with Part 4.3 editable-control & VS Code/sensitive policies."""

    def __init__(
        self,
        *,
        window_resolver: WindowTargetResolver | None = None,
        input_guard: InputTargetGuard | None = None,
        foreground_hwnd_fn: Callable[[], int | None] | None = None,
        focus_inspector_fn: Callable[[int], FocusedControlDetails] | None = None,
    ) -> None:
        if input_guard is not None:
            self._input_guard = input_guard
        else:
            if window_resolver is None:
                from jarvis_lite.tools.application_registry.registry import ApplicationRegistry
                from jarvis_lite.tools.application_registry.resolver import ApplicationResolver
                from jarvis_lite.tools.window_management.discovery import WindowDiscoveryService
                from jarvis_lite.tools.window_management.monitors import MonitorDiscoveryService

                reg = ApplicationRegistry()
                app_res = ApplicationResolver(reg)
                monitors = MonitorDiscoveryService()
                disc = WindowDiscoveryService(app_registry=reg, monitor_service=monitors)
                window_resolver = WindowTargetResolver(discovery=disc, app_resolver=app_res)
            self._input_guard = InputTargetGuard(window_resolver=window_resolver)
        self._get_fg = foreground_hwnd_fn or win32_window_api.get_foreground_hwnd
        self._inspect_focus = focus_inspector_fn or _default_focus_inspector

    def validate_and_inspect(
        self,
        *,
        target: str,
        require_foreground: bool = True,
        require_verified_application: bool = True,
        require_verified_editable_control: bool = True,
        allow_terminal_typing: bool = False,
        allow_sensitive_field_typing: bool = False,
        allow_replace_selection: bool = False,
    ) -> tuple[WindowInfo, GuiTargetInspection]:
        """Resolve application/window, enforce terminal/sensitive guards, and classify focused control."""
        try:
            win = self._input_guard.validate_named_target(
                target,
                require_foreground=require_foreground,
                allow_protected=False,
                allow_terminal=allow_terminal_typing,
                require_verified_identity=require_verified_application,
            )
        except InputTargetError as exc:
            err_code = exc.error_code
            if err_code in {"TERMINAL_TARGET_RESTRICTED", "TARGET_RESTRICTED"}:
                raise TextControlError("TEXT_TARGET_UNSUPPORTED", str(exc)) from exc
            if err_code == "TARGET_NOT_FOREGROUND":
                raise TextControlError("TEXT_TARGET_FOCUS_LOST", str(exc)) from exc
            raise TextControlError("TEXT_TARGET_NOT_FOUND", str(exc)) from exc

        pname = (getattr(win, "process_name", None) or "").lower()
        app_id_low = (win.app_id or "").lower()
        title_low = (win.title or "").lower()

        # Sensitive field heuristics on window title
        if not allow_sensitive_field_typing and any(hint in title_low for hint in _SENSITIVE_TITLE_HINTS):
            raise TextControlError(
                "TEXT_TARGET_UNSUPPORTED",
                f"Target window '{win.app_display_name}' appears to be a sensitive/authentication surface.",
            )

        if not allow_terminal_typing and (
            pname in TERMINAL_PROCESS_NAMES
            or app_id_low in {"cmd", "powershell", "pwsh", "windows_terminal", "wt", "conemu", "mintty"}
            or win.window_class in TERMINAL_WINDOW_CLASSES
        ):
            raise TextControlError(
                "TEXT_TARGET_UNSUPPORTED",
                "Typing into terminal or shell windows is strictly prohibited.",
            )

        focus = self._inspect_focus(win.native_handle)
        if focus.is_password_style and not allow_sensitive_field_typing:
            raise TextControlError(
                "TEXT_TARGET_UNSUPPORTED",
                "Focused control is a password input field; typing blocked.",
            )

        # VS Code surface checks: never inject code into terminal/command palette/chat/settings!
        if "code" in app_id_low or pname == "code.exe":
            if any(bad in title_low for bad in _VSCODE_UNSAFE_TITLE_HINTS):
                raise TextControlError(
                    "TEXT_TARGET_UNSUPPORTED",
                    "VS Code appears focused on a restricted non-editor surface (terminal/palette/settings/chat). Focus an open file editor first.",
                )

        # Control classification
        cls_name = focus.control_class or ""
        if cls_name in _MULTILINE_CONTROL_CLASSES:
            classification = GuiTargetClassification.ELIGIBLE_MULTILINE_EDITOR
            multiline = True
        elif cls_name in _VSCODE_EDITOR_CLASSES and ("code" in app_id_low or pname == "code.exe"):
            classification = GuiTargetClassification.ELIGIBLE_MULTILINE_EDITOR
            multiline = True
        elif not focus.focused_hwnd and not cls_name:
            if require_verified_editable_control:
                raise TextControlError(
                    "EDITABLE_CONTROL_UNVERIFIED",
                    f"Could not verify an active editable control inside '{win.app_display_name}'. Focus the editor cursor explicitly and retry.",
                )
            classification = GuiTargetClassification.UNVERIFIED_CONTROL
            multiline = False
        elif cls_name in {"ToolbarWindow32", "SysTreeView32", "SysListView32", "Button", "msctls_statusbar32"}:
            raise TextControlError(
                "EDITABLE_CONTROL_UNVERIFIED",
                f"Focused control class '{cls_name}' in '{win.app_display_name}' is not an editable text field.",
            )
        else:
            classification = GuiTargetClassification.ELIGIBLE_PLAIN_EDITOR
            multiline = False

        if focus.has_selection and not allow_replace_selection:
            raise TextControlError(
                "TEXT_SELECTION_UNCERTAIN",
                f"Focused control in '{win.app_display_name}' has selected text that typing would overwrite; clear selection first.",
            )

        fg_hwnd = self._get_fg()
        inspection = GuiTargetInspection(
            app_id=win.app_id,
            app_display_name=win.app_display_name,
            window_id=win.window_id,
            native_handle=win.native_handle,
            process_id=win.process_id,
            window_class=win.window_class,
            focused_hwnd=focus.focused_hwnd,
            focused_control_class=focus.control_class,
            classification=classification,
            multiline_capable=multiline,
            has_active_selection=focus.has_selection,
            is_foreground=(fg_hwnd == win.native_handle),
            safe_message=f"Target '{win.app_display_name}' classified as {classification.value}.",
        )
        return win, inspection

    def check_focus_intact(self, win: WindowInfo) -> bool:
        """Return True iff target window remains foreground with unchanged identity."""
        fg = self._get_fg()
        if fg != win.native_handle:
            return False
        try:
            self._input_guard.verify_still_foreground(win)
            return True
        except InputTargetError:
            return False
