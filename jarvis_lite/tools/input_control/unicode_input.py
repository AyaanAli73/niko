"""Multilingual UTF-16 Unicode text validation and Win32 event encoding."""

from __future__ import annotations

import re
import struct
from dataclasses import dataclass

from jarvis_lite.tools.input_control.errors import InputValidationError

_DISALLOWED_CTRL_RE = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")
_LINEBREAK_TAB_RE = re.compile(r"[\r\n\t]")


@dataclass(frozen=True)
class EncodedTextPayload:
    """Validated text payload metadata without storing raw text in logs."""

    text: str
    code_point_count: int
    utf16_units: list[int]

    @property
    def utf16_unit_count(self) -> int:
        return len(self.utf16_units)

    @property
    def native_event_count(self) -> int:
        return len(self.utf16_units) * 2


def validate_and_encode_text(
    text: str,
    *,
    max_length: int = 500,
    hard_max_length: int = 2000,
    allow_multiline: bool = False,
) -> EncodedTextPayload:
    """Validate text payload bounds/control-chars and encode as UTF-16 LE code units."""
    if not isinstance(text, str) or not text:
        raise InputValidationError("Text payload cannot be empty.", "EMPTY_TEXT_PAYLOAD")

    effective_max = min(max_length, hard_max_length)
    if len(text) > effective_max:
        raise InputValidationError(
            f"Text length ({len(text)}) exceeds maximum allowed limit ({effective_max} characters).",
            "TEXT_TOO_LONG",
        )

    if _DISALLOWED_CTRL_RE.search(text):
        raise InputValidationError(
            "Text payload contains unsupported control characters.",
            "UNSUPPORTED_CONTROL_CHARS",
        )

    if not allow_multiline and _LINEBREAK_TAB_RE.search(text):
        raise InputValidationError(
            "Line breaks and tabs are not permitted in single-line text input.",
            "MULTILINE_NOT_ALLOWED",
        )

    try:
        raw_bytes = text.encode("utf-16-le")
    except UnicodeEncodeError as exc:
        raise InputValidationError(
            f"Text contains invalid Unicode surrogates: {exc}",
            "INVALID_UNICODE",
        ) from exc

    units = list(struct.unpack(f"<{len(raw_bytes) // 2}H", raw_bytes))
    return EncodedTextPayload(
        text=text,
        code_point_count=len(text),
        utf16_units=units,
    )


def chunk_utf16_units_safely(units: list[int], chunk_size: int = 32) -> list[list[int]]:
    """Split UTF-16 code units without breaking high/low surrogate pairs (0xD800..0xDBFF + 0xDC00..0xDFFF)."""
    if not units:
        return []
    limit = max(2, int(chunk_size))
    chunks: list[list[int]] = []
    i = 0
    n = len(units)
    while i < n:
        end = min(i + limit, n)
        if end < n:
            last = units[end - 1]
            # Avoid ending a chunk on an unpaired high surrogate
            if 0xD800 <= last <= 0xDBFF:
                if end - 1 > i:
                    end -= 1
                else:
                    end = min(end + 1, n)
        chunks.append(units[i:end])
        i = end
    return chunks
