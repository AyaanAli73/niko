"""Unit tests for allowlisted keyboard keys and prohibited shortcuts."""

from __future__ import annotations

import pytest

from jarvis_lite.tools.input_control.errors import InputValidationError
from jarvis_lite.tools.input_control.shortcuts import (
    VK_CONTROL,
    VK_SHIFT,
    resolve_approved_shortcut,
    resolve_single_key,
)


def test_resolve_single_key_supported_aliases() -> None:
    assert resolve_single_key("Enter").vk == 0x0D
    assert resolve_single_key("esc").canonical == "Escape"
    assert resolve_single_key("tab").vk == 0x09
    assert resolve_single_key("delete").extended is True
    assert resolve_single_key("a").canonical == "A"


def test_resolve_single_key_rejects_unknown_or_empty() -> None:
    for bad in ("", "   ", "win_launch_all", "ctrl+alt+del"):
        with pytest.raises(InputValidationError):
            resolve_single_key(bad)


def test_approved_shortcuts_allowed_and_prohibited_rejected() -> None:
    norm_c, mods_c, key_c = resolve_approved_shortcut("Ctrl + C")
    assert norm_c == "ctrl+c"
    assert mods_c == (VK_CONTROL,)
    assert key_c.canonical == "C"

    norm_st, mods_st, key_st = resolve_approved_shortcut("shift+tab")
    assert norm_st == "shift+tab"
    assert mods_st == (VK_SHIFT,)
    assert key_st.canonical == "Tab"

    for bad in ("alt+f4", "win+r", "win+x", "ctrl+alt+del", "ctrl+shift+esc", "ctrl+alt+f12"):
        with pytest.raises(InputValidationError) as exc:
            resolve_approved_shortcut(bad)
        assert exc.value.error_code == "PROHIBITED_SHORTCUT"

    with pytest.raises(InputValidationError) as exc_unapproved:
        resolve_approved_shortcut("win+e")
    assert exc_unapproved.value.error_code == "UNAPPROVED_SHORTCUT"
