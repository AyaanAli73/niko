"""Mocked tests for clipboard preservation, unpreservable format refusal, sequence conflicts, and restoration."""

from __future__ import annotations

import pytest

from jarvis_lite.tools.file_control.editing.errors import TextControlError
from jarvis_lite.tools.text_control.clipboard_transaction import execute_clipboard_paste_transaction
from jarvis_lite.tools.text_control.models import ClipboardSnapshot
from jarvis_lite.tools.windows_native.input_api import SendInputOutcome


class _FakeClipboardAdapter:
    def __init__(
        self,
        *,
        initial_text: str | None = "Previous user text",
        present_formats: tuple[int, ...] = (13,),
        preservable: bool = True,
        unsupported_reason: str | None = None,
        external_seq_bump_before_paste: bool = False,
        busy_on_set: bool = False,
    ) -> None:
        self.seq = 10
        self.text = initial_text
        self.present_formats = present_formats
        self.preservable = preservable
        self.unsupported_reason = unsupported_reason
        self.external_seq_bump_before_paste = external_seq_bump_before_paste
        self.busy_on_set = busy_on_set
        self.set_history: list[str] = []
        self.cleared = False

    def get_sequence_number(self) -> int:
        if self.external_seq_bump_before_paste:
            self.seq += 1
            self.text = "New user copied text"
        return self.seq

    def inspect_snapshot(self) -> ClipboardSnapshot:
        return ClipboardSnapshot(
            sequence_number=self.seq,
            present_formats=self.present_formats,
            preservable=self.preservable,
            text_content=self.text if self.preservable else None,
            unsupported_reason=self.unsupported_reason,
        )

    def set_unicode_text(self, value: str) -> int:
        if self.busy_on_set:
            raise TextControlError("CLIPBOARD_BUSY", "Clipboard locked.")
        self.text = value
        self.seq += 1
        self.set_history.append(value)
        return self.seq

    def clear_clipboard(self) -> int:
        self.text = None
        self.seq += 1
        self.cleared = True
        return self.seq


def test_clipboard_preserves_and_restores_unicode_text() -> None:
    clip = _FakeClipboardAdapter(initial_text="Secret original 📋")
    vks: list[list[tuple[int, bool, bool]]] = []
    tx = execute_clipboard_paste_transaction(
        text="नमस्ते 🚀",
        preserve_clipboard=True,
        allow_unpreservable_clipboard=False,
        focus_ok_fn=lambda: True,
        adapter=clip,
        send_vk_fn=lambda ev: (vks.append(ev), SendInputOutcome(True, len(ev), len(ev)))[1],
    )
    assert tx["clipboard_restored"] is True
    assert clip.text == "Secret original 📋"
    assert clip.set_history == ["नमस्ते 🚀", "Secret original 📋"]
    assert len(vks) == 1


def test_clipboard_empty_original_clears_after_paste() -> None:
    clip = _FakeClipboardAdapter(initial_text=None, present_formats=(), preservable=True)
    tx = execute_clipboard_paste_transaction(
        text="Inserted",
        preserve_clipboard=True,
        focus_ok_fn=lambda: True,
        adapter=clip,
        send_vk_fn=lambda ev: SendInputOutcome(True, len(ev), len(ev)),
    )
    assert tx["clipboard_restored"] is True
    assert clip.cleared is True
    assert clip.text is None


def test_clipboard_refuses_unpreservable_non_text_formats_by_default() -> None:
    clip = _FakeClipboardAdapter(
        initial_text=None,
        present_formats=(15,),  # CF_HDROP / image / RTF
        preservable=False,
        unsupported_reason="Non-text clipboard data present.",
    )
    with pytest.raises(TextControlError) as exc:
        execute_clipboard_paste_transaction(
            text="Hi",
            preserve_clipboard=True,
            allow_unpreservable_clipboard=False,
            focus_ok_fn=lambda: True,
            adapter=clip,
            send_vk_fn=lambda ev: SendInputOutcome(True, len(ev), len(ev)),
        )
    assert exc.value.error_code == "CLIPBOARD_PRESERVATION_UNSUPPORTED"
    assert clip.set_history == []


def test_clipboard_detects_external_sequence_change_and_skips_clobbering() -> None:
    clip = _FakeClipboardAdapter(initial_text="Old", external_seq_bump_before_paste=True)
    with pytest.raises(TextControlError) as exc:
        execute_clipboard_paste_transaction(
            text="Temporary paste",
            preserve_clipboard=True,
            focus_ok_fn=lambda: True,
            adapter=clip,
            send_vk_fn=lambda ev: SendInputOutcome(True, len(ev), len(ev)),
        )
    assert exc.value.error_code == "CLIPBOARD_CHANGED_EXTERNALLY"
    assert clip.text == "New user copied text"


def test_clipboard_focus_loss_before_update_aborts_without_modifying_clipboard() -> None:
    clip = _FakeClipboardAdapter(initial_text="Keep untouched")
    with pytest.raises(TextControlError) as exc:
        execute_clipboard_paste_transaction(
            text="Nope",
            preserve_clipboard=True,
            focus_ok_fn=lambda: False,
            adapter=clip,
            send_vk_fn=lambda ev: SendInputOutcome(True, len(ev), len(ev)),
        )
    assert exc.value.error_code == "TEXT_TARGET_FOCUS_LOST"
    assert clip.text == "Keep untouched"
