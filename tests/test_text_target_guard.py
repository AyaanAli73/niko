"""Tests for mocked GUI target eligibility guard (terminals, passwords, selections, VS Code surfaces)."""

from __future__ import annotations

import pytest

from jarvis_lite.tools.file_control.editing.errors import TextControlError
from jarvis_lite.tools.text_control.models import GuiTargetClassification
from jarvis_lite.tools.text_control.target_guard import FocusedControlDetails, GuiTextTargetGuard
from jarvis_lite.tools.window_management.models import WindowBounds, WindowInfo, WindowState


def _win(
    *,
    hwnd: int = 500,
    app_id: str = "notepad",
    display: str = "Notepad",
    wcls: str = "Notepad",
    title: str = "draft.txt - Notepad",
) -> WindowInfo:
    return WindowInfo(
        window_id="w1",
        native_handle=hwnd,
        process_id=999,
        process_creation_time=100.0,
        app_id=app_id,
        app_display_name=display,
        title=title,
        window_class=wcls,
        state=WindowState.NORMAL,
        visible=True,
        foreground=True,
        minimized=False,
        maximized=False,
        cloaked=False,
        bounds=WindowBounds(0, 0, 800, 600),
        monitor_id="mon0",
    )


class _StubGuard:
    def __init__(self, win: WindowInfo) -> None:
        self._win = win

    def validate_named_target(self, target: str, **kwargs):
        return self._win

    def verify_still_foreground(self, win: WindowInfo):
        return None


def test_blocks_terminal_password_vscode_non_editor_and_active_selection() -> None:
    term = _win(app_id="windows_terminal", display="Windows Terminal", wcls="CASCADIA_HOSTING_WINDOW_CLASS", title="PowerShell")
    tg_term = GuiTextTargetGuard(
        input_guard=_StubGuard(term),
        foreground_hwnd_fn=lambda: 500,
        focus_inspector_fn=lambda h: FocusedControlDetails(501, "TermControl", False, False),
    )
    with pytest.raises(TextControlError) as t_exc:
        tg_term.validate_and_inspect(target="terminal", allow_terminal_typing=False)
    assert t_exc.value.error_code == "TEXT_TARGET_UNSUPPORTED"

    pwd_win = _win()
    tg_pwd = GuiTextTargetGuard(
        input_guard=_StubGuard(pwd_win),
        foreground_hwnd_fn=lambda: 500,
        focus_inspector_fn=lambda h: FocusedControlDetails(502, "Edit", True, False),
    )
    with pytest.raises(TextControlError) as p_exc:
        tg_pwd.validate_and_inspect(target="notepad", allow_sensitive_field_typing=False)
    assert p_exc.value.error_code == "TEXT_TARGET_UNSUPPORTED"

    vsc_bad = _win(app_id="vscode", display="Visual Studio Code", wcls="Chrome_WidgetWin_1", title="Terminal - PowerShell - Visual Studio Code")
    tg_vsc = GuiTextTargetGuard(
        input_guard=_StubGuard(vsc_bad),
        foreground_hwnd_fn=lambda: 500,
        focus_inspector_fn=lambda h: FocusedControlDetails(503, "Chrome_RenderWidgetHostHWND", False, False),
    )
    with pytest.raises(TextControlError) as v_exc:
        tg_vsc.validate_and_inspect(target="vscode")
    assert v_exc.value.error_code == "TEXT_TARGET_UNSUPPORTED"

    sel_win = _win()
    tg_sel = GuiTextTargetGuard(
        input_guard=_StubGuard(sel_win),
        foreground_hwnd_fn=lambda: 500,
        focus_inspector_fn=lambda h: FocusedControlDetails(504, "Edit", False, True),
    )
    with pytest.raises(TextControlError) as s_exc:
        tg_sel.validate_and_inspect(target="notepad", allow_replace_selection=False)
    assert s_exc.value.error_code == "TEXT_SELECTION_UNCERTAIN"


def test_accepts_vscode_open_file_editor_and_notepad_control() -> None:
    vsc_ok = _win(app_id="vscode", display="Visual Studio Code", wcls="Chrome_WidgetWin_1", title="main.py - jarvis_lite - Visual Studio Code")
    tg_ok = GuiTextTargetGuard(
        input_guard=_StubGuard(vsc_ok),
        foreground_hwnd_fn=lambda: 500,
        focus_inspector_fn=lambda h: FocusedControlDetails(505, "Chrome_RenderWidgetHostHWND", False, False),
    )
    _, insp = tg_ok.validate_and_inspect(target="vscode")
    assert insp.classification == GuiTargetClassification.ELIGIBLE_MULTILINE_EDITOR
    assert insp.multiline_capable is True
