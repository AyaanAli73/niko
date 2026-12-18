"""Literal-aware lexical tokenizer recording original offsets and token kinds."""

from __future__ import annotations

import re

from jarvis_lite.brain.literal_parser import QuotedSpan, extract_quoted_spans
from jarvis_lite.brain.models import TokenKind, TokenSpan

_DEVANAGARI_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")
_URL_RE = re.compile(r"^(?:https?://\S+|[A-Za-z0-9\-]+\.[A-Za-z]{2,}(?::\d{1,5})?(?:/\S*)?)$", re.IGNORECASE)
_PATH_RE = re.compile(r"^(?:[A-Za-z]:[/\\]\S*|\\\\\S+|\.\.?[/\\]\S*|[\w.\-]+[/\\][\w.\-/\\]+)$")
_NUMBER_RE = re.compile(r"^-?\d+(?:\.\d+)?%?$")

_BASIC_COMMAND_WORDS = frozenset(
    {
        "open",
        "launch",
        "start",
        "close",
        "minimize",
        "maximize",
        "restore",
        "focus",
        "search",
        "find",
        "play",
        "pause",
        "resume",
        "stop",
        "cancel",
        "create",
        "make",
        "rename",
        "type",
        "write",
        "append",
        "read",
        "show",
        "set",
        "increase",
        "decrease",
        "mute",
        "unmute",
        "kholo",
        "khol",
        "band",
        "karo",
        "dhundo",
        "khojo",
        "chalao",
        "roko",
        "banao",
        "likho",
        "dikhao",
        "batao",
        "badhao",
        "ghatao",
        "kam",
        "mat",
        "nahi",
        "nahin",
        "खोलो",
        "बंद",
        "करो",
        "खोजो",
        "ढूंढो",
        "चलाओ",
        "बनाओ",
        "लिखो",
        "दिखाओ",
        "बढ़ाओ",
        "घटाओ",
        "कम",
        "मत",
        "नहीं",
    }
)


def _classify_token(raw: str, known_aliases: frozenset[str]) -> TokenKind:
    stripped = raw.strip()
    if not stripped:
        return TokenKind.PUNCTUATION
    if all(not ch.isalnum() and ch not in {"_", "/", "\\", ":", "."} for ch in stripped):
        return TokenKind.PUNCTUATION
    low = stripped.lower()
    ascii_digits = low.translate(_DEVANAGARI_DIGITS)
    if _NUMBER_RE.match(ascii_digits):
        return TokenKind.NUMBER
    if _PATH_RE.match(stripped):
        return TokenKind.PATH
    if _URL_RE.match(stripped):
        return TokenKind.URL
    if low in known_aliases:
        return TokenKind.ALIAS
    if low in _BASIC_COMMAND_WORDS:
        return TokenKind.COMMAND_WORD
    return TokenKind.UNCLASSIFIED


def tokenize_with_spans(
    text: str,
    *,
    quoted_spans: tuple[QuotedSpan, ...] | None = None,
    known_aliases: frozenset[str] = frozenset(),
    max_tokens: int = 512,
) -> tuple[TokenSpan, ...]:
    """Tokenize text cleanly while preserving quoted spans and character offsets."""
    spans = extract_quoted_spans(text) if quoted_spans is None else quoted_spans
    span_by_start = {s.start_offset: s for s in spans}
    tokens: list[TokenSpan] = []

    idx = 0
    length = len(text)
    while idx < length and len(tokens) < max_tokens:
        if idx in span_by_start:
            qs = span_by_start[idx]
            tokens.append(
                TokenSpan(
                    raw_value=qs.raw_with_quotes,
                    normalized_value=qs.literal_value,
                    start_offset=qs.start_offset,
                    end_offset=qs.end_offset,
                    token_kind=TokenKind.QUOTED_LITERAL,
                )
            )
            idx = qs.end_offset
            continue

        if text[idx].isspace():
            idx += 1
            continue

        start = idx
        while idx < length and not text[idx].isspace() and idx not in span_by_start:
            idx += 1

        raw_tok = text[start:idx]
        # Separate trailing clause punctuation outside paths/URLs
        core = raw_tok
        trailing = ""
        if len(core) > 1 and core[-1] in {",", ";", "?", "!"} and not _URL_RE.match(core):
            trailing = core[-1]
            core = core[:-1]

        if core:
            tokens.append(
                TokenSpan(
                    raw_value=core,
                    normalized_value=core.lower(),
                    start_offset=start,
                    end_offset=start + len(core),
                    token_kind=_classify_token(core, known_aliases),
                )
            )
        if trailing and len(tokens) < max_tokens:
            t_start = start + len(core)
            tokens.append(
                TokenSpan(
                    raw_value=trailing,
                    normalized_value=trailing,
                    start_offset=t_start,
                    end_offset=t_start + 1,
                    token_kind=TokenKind.PUNCTUATION,
                )
            )

    return tuple(tokens)
