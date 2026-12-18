"""Surrogate-safe bounded Unicode & literal multiline SendInput chunk execution."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from typing import Any

from jarvis_lite.tools.file_control.editing.errors import TextControlError
from jarvis_lite.tools.input_control.errors import InputValidationError
from jarvis_lite.tools.input_control.unicode_input import (
    chunk_utf16_units_safely,
    validate_and_encode_text,
)
from jarvis_lite.tools.text_control.models import GuiTextOutcome
from jarvis_lite.tools.windows_native.input_api import SendInputOutcome, win32_input_api

VK_RETURN = 0x0D
VK_TAB = 0x09


def _cancelled(tok: Any) -> bool:
    if tok is None:
        return False
    if isinstance(tok, threading.Event):
        return tok.is_set()
    attr = getattr(tok, "is_cancelled", None)
    return bool(attr() if callable(attr) else attr)


def prepare_unicode_lines(
    text: str,
    *,
    max_characters: int,
    allow_multiline: bool,
) -> list[str]:
    """Validate text payload boundaries & surrogates without case-folding or translation."""
    try:
        payload = validate_and_encode_text(
            text,
            max_length=max_characters,
            hard_max_length=max_characters,
            allow_multiline=allow_multiline,
        )
    except InputValidationError as exc:
        if exc.error_code == "INVALID_UNICODE":
            raise TextControlError("UNICODE_INPUT_UNSUPPORTED", str(exc)) from exc
        if exc.error_code == "TEXT_TOO_LONG":
            raise TextControlError("TEXT_PAYLOAD_TOO_LARGE", str(exc)) from exc
        raise TextControlError("UNICODE_INPUT_UNSUPPORTED", str(exc)) from exc

    _ = payload
    normalized_lines = text.replace("\r\n", "\n").replace("\r", "\n")
    return normalized_lines.split("\n")


def submit_unicode_batches(
    *,
    lines: list[str],
    chunk_characters: int,
    typing_delay_ms: int,
    deadline_monotonic: float,
    focus_ok_fn: Callable[[], bool],
    send_unicode_fn: Callable[[list[int]], SendInputOutcome] | None = None,
    send_vk_fn: Callable[[list[tuple[int, bool, bool]]], SendInputOutcome] | None = None,
    cancel_token: Any = None,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> dict[str, Any]:
    """Submit surrogate-safe KEYEVENTF_UNICODE chunks and explicit Enter key events between lines."""
    u_fn = send_unicode_fn or win32_input_api.send_unicode_units
    vk_fn = send_vk_fn or win32_input_api.send_vk_events

    total_code_points = sum(len(ln) for ln in lines) + max(0, len(lines) - 1)
    total_units = sum(len(ln.encode("utf-16-le")) // 2 for ln in lines) + max(0, len(lines) - 1)

    units_submitted = 0
    chars_submitted = 0
    delay_sec = max(0.0, typing_delay_ms / 1000.0)

    for line_idx, line in enumerate(lines):
        if line:
            line_units = validate_and_encode_text(line, max_length=len(line) + 1, hard_max_length=10000, allow_multiline=True).utf16_units
            # Build surrogate-safe chunks matching ~chunk_characters code points
            chunks = chunk_utf16_units_safely(line_units, max(4, chunk_characters))
            for chunk in chunks:
                if _cancelled(cancel_token):
                    return {
                        "outcome": GuiTextOutcome.TEXT_INSERTION_CANCELLED,
                        "code_points_requested": total_code_points,
                        "code_points_submitted": chars_submitted,
                        "utf16_units_requested": total_units,
                        "utf16_units_submitted": units_submitted,
                        "error_code": "CANCELLED",
                        "message": f"Typing cancelled after {chars_submitted} of {total_code_points} characters.",
                    }
                if time.monotonic() >= deadline_monotonic:
                    return {
                        "outcome": GuiTextOutcome.TEXT_PARTIALLY_SUBMITTED if chars_submitted else GuiTextOutcome.TEXT_INSERTION_FAILED,
                        "code_points_requested": total_code_points,
                        "code_points_submitted": chars_submitted,
                        "utf16_units_requested": total_units,
                        "utf16_units_submitted": units_submitted,
                        "error_code": "TEXT_TIMEOUT",
                        "message": f"Typing deadline expired after {chars_submitted} of {total_code_points} characters.",
                    }
                if not focus_ok_fn():
                    return {
                        "outcome": GuiTextOutcome.TEXT_TARGET_FOCUS_LOST,
                        "code_points_requested": total_code_points,
                        "code_points_submitted": chars_submitted,
                        "utf16_units_requested": total_units,
                        "utf16_units_submitted": units_submitted,
                        "error_code": "TEXT_TARGET_FOCUS_LOST",
                        "message": "Sir, target application ka focus change ho gaya. Maine further typing rok di hai.",
                    }

                out = u_fn(chunk)
                # Each UTF-16 code unit maps to 2 events (down+up)
                sent_units_here = out.submitted // 2
                units_submitted += sent_units_here
                # Decode sent chunk strictly to count exact code points submitted!
                raw_b = b"".join(u.to_bytes(2, "little") for u in chunk[:sent_units_here])
                try:
                    chars_submitted += len(raw_b.decode("utf-16-le"))
                except UnicodeDecodeError:
                    chars_submitted += sent_units_here

                if not out.success:
                    return {
                        "outcome": GuiTextOutcome.TEXT_PARTIALLY_SUBMITTED if chars_submitted else GuiTextOutcome.TEXT_INSERTION_FAILED,
                        "code_points_requested": total_code_points,
                        "code_points_submitted": chars_submitted,
                        "utf16_units_requested": total_units,
                        "utf16_units_submitted": units_submitted,
                        "error_code": "TEXT_INPUT_PARTIAL" if chars_submitted else "UNICODE_INPUT_UNSUPPORTED",
                        "message": f"Unicode SendInput partially submitted ({chars_submitted}/{total_code_points} chars).",
                    }
                if delay_sec > 0:
                    sleep_fn(delay_sec)

        # Insert newline cleanly between lines ONLY after literal line text
        if line_idx < len(lines) - 1:
            if _cancelled(cancel_token):
                return {
                    "outcome": GuiTextOutcome.TEXT_INSERTION_CANCELLED,
                    "code_points_requested": total_code_points,
                    "code_points_submitted": chars_submitted,
                    "utf16_units_requested": total_units,
                    "utf16_units_submitted": units_submitted,
                    "error_code": "CANCELLED",
                    "message": f"Typing cancelled before newline after {chars_submitted} characters.",
                }
            if not focus_ok_fn():
                return {
                    "outcome": GuiTextOutcome.TEXT_TARGET_FOCUS_LOST,
                    "code_points_requested": total_code_points,
                    "code_points_submitted": chars_submitted,
                    "utf16_units_requested": total_units,
                    "utf16_units_submitted": units_submitted,
                    "error_code": "TEXT_TARGET_FOCUS_LOST",
                    "message": "Target window lost focus before newline insertion; typing stopped.",
                }
            nl_out = vk_fn([(VK_RETURN, False, False), (VK_RETURN, True, False)])
            if not nl_out.success:
                return {
                    "outcome": GuiTextOutcome.TEXT_PARTIALLY_SUBMITTED,
                    "code_points_requested": total_code_points,
                    "code_points_submitted": chars_submitted,
                    "utf16_units_requested": total_units,
                    "utf16_units_submitted": units_submitted,
                    "error_code": "TEXT_INPUT_PARTIAL",
                    "message": "Multiline newline submission failed mid-text.",
                }
            chars_submitted += 1
            units_submitted += 1

    return {
        "outcome": GuiTextOutcome.TEXT_INPUT_SUBMITTED_UNVERIFIED,
        "code_points_requested": total_code_points,
        "code_points_submitted": chars_submitted,
        "utf16_units_requested": total_units,
        "utf16_units_submitted": units_submitted,
        "error_code": None,
        "message": f"Submitted {chars_submitted} Unicode characters via KEYEVENTF_UNICODE.",
    }
