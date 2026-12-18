"""Bounded deterministic diff and edit preview builder (no persistence or AI transmission)."""

from __future__ import annotations

import difflib

from jarvis_lite.tools.file_control.editing.models import NewlineStyle, TextEditPreview


def build_edit_preview(
    *,
    original_text: str,
    proposed_text: str,
    original_bytes_len: int,
    resulting_bytes_len: int,
    matched_count: int,
    encoding: str,
    newline_style: NewlineStyle,
    backup_required: bool,
    confirmation_required: bool,
    max_diff_lines: int = 200,
    max_preview_characters: int = 8000,
) -> TextEditPreview:
    """Compute bounded unified diff and summary counts for a proposed text edit."""
    orig_lines = original_text.splitlines(keepends=True)
    prop_lines = proposed_text.splitlines(keepends=True)
    diff_iter = difflib.unified_diff(
        orig_lines,
        prop_lines,
        fromfile="before",
        tofile="after",
        n=2,
    )

    lines_out: list[str] = []
    changed_lines = 0
    truncated = False
    char_budget = max(256, int(max_preview_characters))
    line_budget = max(10, int(max_diff_lines))
    total_chars = 0

    for line in diff_iter:
        if (line.startswith("+") and not line.startswith("+++")) or (
            line.startswith("-") and not line.startswith("---")
        ):
            changed_lines += 1
        if len(lines_out) >= line_budget or (total_chars + len(line)) > char_budget:
            truncated = True
            break
        lines_out.append(line)
        total_chars += len(line)

    diff_text = "".join(lines_out)
    if truncated:
        diff_text = diff_text.rstrip("\n") + "\n... [diff preview truncated]"

    return TextEditPreview(
        original_char_count=len(original_text),
        proposed_char_count=len(proposed_text),
        original_size_bytes=original_bytes_len,
        resulting_size_bytes=resulting_bytes_len,
        matched_count=matched_count,
        changed_lines=changed_lines,
        diff_preview=diff_text,
        diff_truncated=truncated,
        encoding=encoding,
        newline_style=newline_style.value,
        backup_required=backup_required,
        confirmation_required=confirmation_required,
    )
