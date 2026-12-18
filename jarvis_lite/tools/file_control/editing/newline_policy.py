"""Newline-style detection and conservative preservation helpers."""

from __future__ import annotations

from jarvis_lite.tools.file_control.editing.models import NewlineStyle


def detect_newline_style(text: str) -> NewlineStyle:
    """Detect CRLF, LF, CR, MIXED, or NONE without altering text."""
    crlf_count = text.count("\r\n")
    stripped = text.replace("\r\n", "")
    lf_only = stripped.count("\n")
    cr_only = stripped.count("\r")

    present = sum(1 for c in (crlf_count, lf_only, cr_only) if c > 0)
    if present == 0:
        return NewlineStyle.NONE
    if present > 1:
        return NewlineStyle.MIXED
    if crlf_count > 0:
        return NewlineStyle.CRLF
    if lf_only > 0:
        return NewlineStyle.LF
    return NewlineStyle.CR


def newline_sequence_for_style(style: NewlineStyle, *, default_newline: str = "crlf") -> str:
    """Return concrete newline sequence for newly inserted lines only."""
    if style == NewlineStyle.CRLF:
        return "\r\n"
    if style == NewlineStyle.LF:
        return "\n"
    if style == NewlineStyle.CR:
        return "\r"
    return "\r\n" if default_newline.lower() == "crlf" else "\n"


def normalize_inserted_fragment(
    fragment: str,
    *,
    target_style: NewlineStyle,
    default_newline: str = "crlf",
    preserve_mixed_literal: bool = True,
) -> str:
    """Align newlines in a newly inserted text fragment without altering existing untouched file content."""
    if "\n" not in fragment and "\r" not in fragment:
        return fragment
    if target_style == NewlineStyle.MIXED and preserve_mixed_literal:
        seq = "\r\n" if default_newline.lower() == "crlf" else "\n"
    else:
        seq = newline_sequence_for_style(target_style, default_newline=default_newline)

    canonical_lf = fragment.replace("\r\n", "\n").replace("\r", "\n")
    return canonical_lf.replace("\n", seq)
