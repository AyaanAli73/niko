"""Span-preserving Unicode tokenizer for English, Devanagari, and Hinglish transcripts."""

from __future__ import annotations

import re

from jarvis_lite.voice.normalization.models import NormalizationToken
from jarvis_lite.voice.normalization.unicode_policy import detect_script_of_span

# Match quoted blocks, URLs/emails/filenames/C++ tokens, Devanagari words with matras/combining marks,
# ASCII/Latin words, or single punctuation characters (including Devanagari danda/double danda).
_TOKEN_RE = re.compile(
    r'"[^"]*"'
    r"|'[^']*'"
    r"|“[^”]*”"
    r"|‘[^’]*’"
    r"|https?://[^\s,।॥?!]+"
    r"|[A-Za-z0-9_.+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"
    r"|[A-Za-z0-9\u0900-\u097F]+(?:[.+_-][A-Za-z0-9\u0900-\u097F]+|\+\+)*"
    r"|[^\s]",
    re.UNICODE,
)


def tokenize_transcript(text: str, *, max_tokens: int = 512) -> tuple[NormalizationToken, ...]:
    """Tokenize text while retaining exact character offsets and Unicode combining sequences."""
    tokens: list[NormalizationToken] = []
    for m in _TOKEN_RE.finditer(text):
        raw = m.group(0)
        start, end = m.span()
        if raw.startswith(('"', "'", "“", "‘")) and len(raw) >= 2:
            kind = "QUOTED_LITERAL"
        elif raw.startswith(("http://", "https://")):
            kind = "URL"
        elif "@" in raw and "." in raw:
            kind = "EMAIL"
        elif raw in {".", ",", "!", "?", "।", "॥", ":", ";"}:
            kind = "PUNCTUATION"
        elif raw.replace("+", "", 1).isdigit():
            kind = "NUMBER"
        else:
            kind = "WORD"

        tokens.append(
            NormalizationToken(
                raw_value=raw,
                normalized_value=raw,
                start_offset=start,
                end_offset=end,
                script=detect_script_of_span(raw),
                token_kind=kind,
            )
        )
        if len(tokens) >= max_tokens:
            break
    return tuple(tokens)
