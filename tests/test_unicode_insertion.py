"""Tests for surrogate-safe UTF-16 batching, multilingual/multiline insertion, focus-loss abort, and cancellation."""

from __future__ import annotations

import threading

import pytest

from jarvis_lite.config.defaults import get_default_config_dict
from jarvis_lite.config.loader import build_config_from_dict
from jarvis_lite.tools.file_control.editing.errors import TextControlError
from jarvis_lite.tools.input_control.unicode_input import (
    chunk_utf16_units_safely,
    validate_and_encode_text,
)
from jarvis_lite.tools.text_control.models import GuiTextOutcome
from jarvis_lite.tools.text_control.target_guard import FocusedControlDetails, GuiTextTargetGuard
from jarvis_lite.tools.text_control.typing_service import GuiTypingService
from jarvis_lite.tools.window_management.models import WindowBounds, WindowInfo, WindowState
from jarvis_lite.tools.windows_native.input_api import SendInputOutcome


def _fake_win(*, hwnd: int = 101, app_id: str = "notepad", wcls: str = "Notepad", title: str = "Untitled - Notepad") -> WindowInfo:
    return WindowInfo(
        window_id="w1",
        native_handle=hwnd,
        process_id=4242,
        process_creation_time=100.0,
        app_id=app_id,
        app_display_name="Notepad",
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


class _StubInputGuard:
    def __init__(self, win: WindowInfo) -> None:
        self._win = win

    def validate_named_target(self, target: str, **kwargs):
        return self._win

    def verify_still_foreground(self, win: WindowInfo):
        return None


def _build_mock_typing_service(
    *,
    win: WindowInfo | None = None,
    focus_details: FocusedControlDetails | None = None,
    fg_sequence: list[int] | None = None,
    sent_unicode: list[list[int]] | None = None,
    sent_vks: list[list[tuple[int, bool, bool]]] | None = None,
    readback_text: str | None = None,
    config_overrides: dict | None = None,
) -> GuiTypingService:
    w = win or _fake_win()
    fd = focus_details or FocusedControlDetails(focused_hwnd=202, control_class="RichEditD2DPT", is_password_style=False, has_selection=False)
    seq = list(fg_sequence) if fg_sequence is not None else [w.native_handle]
    idx = {"i": 0}

    def _fg() -> int:
        i = min(idx["i"], len(seq) - 1)
        idx["i"] += 1
        return seq[i]

    guard = GuiTextTargetGuard(
        input_guard=_StubInputGuard(w),
        foreground_hwnd_fn=_fg,
        focus_inspector_fn=lambda hwnd: fd,
    )

    u_log = sent_unicode if sent_unicode is not None else []
    vk_log = sent_vks if sent_vks is not None else []

    def _send_u(units: list[int]) -> SendInputOutcome:
        u_log.append(list(units))
        return SendInputOutcome(success=True, requested=len(units), submitted=len(units))

    def _send_vk(events: list[tuple[int, bool, bool]]) -> SendInputOutcome:
        vk_log.append(list(events))
        return SendInputOutcome(success=True, requested=len(events), submitted=len(events))

    raw = get_default_config_dict()
    raw["text_gui"]["enabled"] = True
    if config_overrides:
        raw["text_gui"].update(config_overrides)
    cfg = build_config_from_dict(raw).text_gui

    return GuiTypingService(
        config=cfg,
        target_guard=guard,
        send_unicode_fn=_send_u,
        send_vk_fn=_send_vk,
        readback_fn=(lambda: readback_text) if readback_text is not None else None,
        sleep_fn=lambda _: None,
    )


def test_surrogate_pair_chunking_never_splits_astral_code_points() -> None:
    text = "नमस्ते 😀🚀✨🌍"
    enc = validate_and_encode_text(text, max_length=200, hard_max_length=200, allow_multiline=True)
    # Chunk size 7 would land right inside a UTF-16 surrogate pair if naive!
    chunks = chunk_utf16_units_safely(enc.utf16_units, chunk_size=7)
    reconstructed = b"".join(int(u).to_bytes(2, "little") for c in chunks for u in c).decode("utf-16-le")
    assert reconstructed == text
    # Verify every chunk individually decodes as valid UTF-16 without unpaired surrogates
    for chunk in chunks:
        b"".join(int(u).to_bytes(2, "little") for u in chunk).decode("utf-16-le")


def test_multiline_hindi_emoji_sendinput_and_distinct_verification_outcomes() -> None:
    u_log: list[list[int]] = []
    vk_log: list[list[tuple[int, bool, bool]]] = []
    svc = _build_mock_typing_service(sent_unicode=u_log, sent_vks=vk_log, readback_text=None)

    res = svc.type_text(target="notepad", text="नमस्ते दुनिया\nLine 2 😀", typing_delay_ms=0)
    assert res.status == "WARNING"
    assert res.outcome == GuiTextOutcome.TEXT_INPUT_SUBMITTED_UNVERIFIED
    assert res.actual_inserted_text_verified is False
    assert res.input_submission_complete is True
    # Must contain VK_RETURN press+release between the two lines
    assert any(ev[0][0] == 0x0D for ev in vk_log)

    # With readback verification matching intended text -> TEXT_INSERTION_VERIFIED
    svc_rb = _build_mock_typing_service(readback_text="नमस्ते दुनिया\nLine 2 😀")
    res_rb = svc_rb.type_text(target="notepad", text="नमस्ते दुनिया\nLine 2 😀", allow_readback_verification=True, typing_delay_ms=0)
    assert res_rb.status == "OK"
    assert res_rb.outcome == GuiTextOutcome.TEXT_INSERTION_VERIFIED
    assert res_rb.actual_inserted_text_verified is True


def test_dry_run_emits_zero_input_events() -> None:
    u_log: list[list[int]] = []
    vk_log: list[list[tuple[int, bool, bool]]] = []
    svc = _build_mock_typing_service(sent_unicode=u_log, sent_vks=vk_log)
    res = svc.type_text(target="notepad", text="Hello 🚀", dry_run=True)
    assert res.outcome == GuiTextOutcome.DRY_RUN_COMPLETED
    assert res.side_effect_possible is False
    assert u_log == [] and vk_log == []


def test_mid_typing_focus_loss_and_cancellation_stop_remaining_batches() -> None:
    u_log: list[list[int]] = []
    # Initial validate + initial check_focus pass (101), then focus shifts to 999
    svc = _build_mock_typing_service(
        fg_sequence=[101, 101, 101, 999],
        sent_unicode=u_log,
        config_overrides={"chunk_characters": 4},
    )
    res = svc.type_text(target="notepad", text="ABCDEFGHIJKLMNOPQRST", typing_delay_ms=0)
    assert res.status == "FAILED"
    assert res.outcome == GuiTextOutcome.TEXT_TARGET_FOCUS_LOST
    assert res.error_code == "TEXT_TARGET_FOCUS_LOST"

    tok = threading.Event()
    tok.set()
    svc2 = _build_mock_typing_service()
    res_c = svc2.type_text(target="notepad", text="Hello", cancel_token=tok, typing_delay_ms=0)
    assert res_c.status == "CANCELLED"
    assert res_c.outcome == GuiTextOutcome.TEXT_INSERTION_CANCELLED


def test_multiline_blocked_on_single_line_control() -> None:
    # A control class not in multiline whitelist -> ELIGIBLE_PLAIN_EDITOR (multiline=False)
    fd = FocusedControlDetails(focused_hwnd=202, control_class="CustomSingleLineBox", is_password_style=False, has_selection=False)
    svc = _build_mock_typing_service(focus_details=fd)
    with pytest.raises(TextControlError) as exc:
        svc.type_text(target="notepad", text="Line 1\nLine 2")
    assert exc.value.error_code == "TEXT_TARGET_UNSUPPORTED"
