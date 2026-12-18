"""Conservative read-back verification for verified test-owned or explicit GUI editors."""

from __future__ import annotations

import ctypes
import platform
from collections.abc import Callable
from dataclasses import dataclass

from jarvis_lite.tools.text_control.models import GuiTextOutcome

WM_GETTEXT = 0x000D
WM_GETTEXTLENGTH = 0x000E


@dataclass(frozen=True)
class GuiInsertionVerification:
    outcome: GuiTextOutcome
    verified: bool
    message: str


def _default_control_readback(focused_hwnd: int, max_chars: int = 8192) -> str | None:
    """Safely read bounded control text only when caller opted into verification (e.g., owned test window)."""
    if platform.system() != "Windows" or not focused_hwnd:
        return None
    try:
        import ctypes.wintypes as wintypes

        u32 = ctypes.windll.user32
        length = int(u32.SendMessageW(wintypes.HWND(focused_hwnd), WM_GETTEXTLENGTH, 0, 0))
        if length <= 0 or length > max_chars:
            return None
        buf = ctypes.create_unicode_buffer(length + 2)
        copied = int(u32.SendMessageW(wintypes.HWND(focused_hwnd), WM_GETTEXT, length + 1, ctypes.byref(buf)))
        return buf.value[:copied] if copied >= 0 else None
    except (AttributeError, OSError):
        return None


def verify_gui_insertion(
    *,
    intended_text: str,
    focused_hwnd: int | None,
    allow_readback: bool = False,
    readback_fn: Callable[[], str | None] | None = None,
) -> GuiInsertionVerification:
    """Distinguish verified text readback (test-owned / explicit) from input-submitted unverified."""
    if readback_fn is None and not allow_readback:
        return GuiInsertionVerification(
            outcome=GuiTextOutcome.TEXT_INPUT_SUBMITTED_UNVERIFIED,
            verified=False,
            message="Sir, text input submit kar diya hai, lekin actual inserted content verify nahi paya (not saved).",
        )

    observed = readback_fn() if readback_fn is not None else _default_control_readback(focused_hwnd or 0)
    if observed is None:
        return GuiInsertionVerification(
            outcome=GuiTextOutcome.TEXT_INPUT_SUBMITTED_UNVERIFIED,
            verified=False,
            message="Input submitted, but control text read-back was unavailable.",
        )

    norm_obs = observed.replace("\r\n", "\n").replace("\r", "\n")
    norm_exp = intended_text.replace("\r\n", "\n").replace("\r", "\n")
    if norm_exp in norm_obs:
        return GuiInsertionVerification(
            outcome=GuiTextOutcome.TEXT_INSERTION_VERIFIED,
            verified=True,
            message="Verified inserted Unicode text matches observed editor content (document not auto-saved).",
        )

    return GuiInsertionVerification(
        outcome=GuiTextOutcome.TEXT_INPUT_SUBMITTED_UNVERIFIED,
        verified=False,
        message="Input events were submitted, but observed control text did not contain full expected payload.",
    )
