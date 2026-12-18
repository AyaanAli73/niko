"""Short-lived, conflict-aware clipboard preservation transaction for optional fallback paste."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from jarvis_lite.tools.file_control.editing.errors import TextControlError
from jarvis_lite.tools.text_control.clipboard_adapter import (
    Win32ClipboardAdapter,
    win32_clipboard_adapter,
)
from jarvis_lite.tools.windows_native.input_api import SendInputOutcome, win32_input_api

VK_CONTROL = 0x11
VK_V = 0x56


def execute_clipboard_paste_transaction(
    *,
    text: str,
    preserve_clipboard: bool = True,
    allow_unpreservable_clipboard: bool = False,
    focus_ok_fn: Callable[[], bool],
    adapter: Win32ClipboardAdapter | Any | None = None,
    send_vk_fn: Callable[[list[tuple[int, bool, bool]]], SendInputOutcome] | None = None,
) -> dict[str, Any]:
    """Snapshot CF_UNICODETEXT, detect external changes, submit Ctrl+V, and safely restore original text."""
    clip = adapter or win32_clipboard_adapter
    vk_fn = send_vk_fn or win32_input_api.send_vk_events

    snap = clip.inspect_snapshot()
    if preserve_clipboard and not snap.preservable and not allow_unpreservable_clipboard:
        raise TextControlError(
            "CLIPBOARD_PRESERVATION_UNSUPPORTED",
            snap.unsupported_reason or "Existing clipboard formats cannot be preserved safely.",
        )

    if not focus_ok_fn():
        raise TextControlError(
            "TEXT_TARGET_FOCUS_LOST",
            "Target window lost focus before clipboard update; clipboard untouched.",
        )

    seq_after_set = clip.set_unicode_text(text)
    restored: bool | None = None
    warnings: list[str] = []

    try:
        if not focus_ok_fn():
            raise TextControlError(
                "TEXT_TARGET_FOCUS_LOST",
                "Target window lost focus before paste shortcut.",
                side_effect_possible=False,
            )
        if clip.get_sequence_number() != seq_after_set:
            warnings.append("Clipboard modified externally before paste; automatic restoration skipped.")
            raise TextControlError(
                "CLIPBOARD_CHANGED_EXTERNALLY",
                "Sir, clipboard mein naya data aa gaya tha. Maine use overwrite nahi kiya.",
                details={"restored": False},
            )

        out = vk_fn(
            [
                (VK_CONTROL, False, False),
                (VK_V, False, False),
                (VK_V, True, False),
                (VK_CONTROL, True, False),
            ]
        )
        if not out.success:
            raise TextControlError(
                "TEXT_INPUT_PARTIAL",
                "Paste shortcut submission failed cleanly.",
                side_effect_possible=out.submitted > 0,
            )
    finally:
        if preserve_clipboard:
            # Restore ONLY if clipboard still holds our temporary transaction sequence!
            cur_seq = clip.get_sequence_number()
            if cur_seq == seq_after_set:
                try:
                    if snap.text_content is not None:
                        clip.set_unicode_text(snap.text_content)
                    else:
                        clip.clear_clipboard()
                    restored = True
                except TextControlError:
                    restored = False
                    warnings.append("Failed to restore previous clipboard state.")
            else:
                restored = False
                warnings.append("Clipboard changed externally during transaction; automatic restoration skipped to preserve newer data.")

    return {
        "submitted": True,
        "clipboard_restored": restored,
        "warnings": tuple(warnings),
    }
