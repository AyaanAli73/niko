"""Literal-preserving quotation scanning and masking without eval or escape corruption."""

from __future__ import annotations

from jarvis_lite.brain.models import QuotedSpan

_QUOTE_PAIRS: dict[str, str] = {
    '"': '"',
    "'": "'",
    "“": "”",
    "‘": "’",
}
_CLOSING_ONLY = frozenset({"”", "’"})
_MASK_PREFIX = "__BQL_"


class MalformedQuoteError(ValueError):
    """Raised when input contains unbalanced or unclosed quotes."""

    def __init__(self, message: str, error_code: str = "UNBALANCED_QUOTES") -> None:
        super().__init__(message)
        self.error_code = error_code


def _is_word_internal_apostrophe(text: str, idx: int, ch: str) -> bool:
    if ch not in {"'", "’"}:
        return False
    prev_alnum = idx > 0 and text[idx - 1].isalnum()
    next_alnum = idx + 1 < len(text) and text[idx + 1].isalnum()
    return prev_alnum and next_alnum


def extract_quoted_spans(text: str) -> tuple[QuotedSpan, ...]:
    """Scan text left-to-right and return balanced QuotedSpan records with exact offsets."""
    spans: list[QuotedSpan] = []
    open_char: str | None = None
    expected_close: str | None = None
    start_idx = -1

    for idx, ch in enumerate(text):
        if expected_close is None:
            if ch in _QUOTE_PAIRS:
                if _is_word_internal_apostrophe(text, idx, ch):
                    continue
                open_char = ch
                expected_close = _QUOTE_PAIRS[ch]
                start_idx = idx
            elif ch in _CLOSING_ONLY:
                if _is_word_internal_apostrophe(text, idx, ch):
                    continue
                raise MalformedQuoteError("Input contains an unmatched closing quotation mark.")
        else:
            if ch == expected_close:
                raw_with_quotes = text[start_idx : idx + 1]
                spans.append(
                    QuotedSpan(
                        raw_with_quotes=raw_with_quotes,
                        literal_value=text[start_idx + 1 : idx],
                        start_offset=start_idx,
                        end_offset=idx + 1,
                        quote_char=open_char or ch,
                    )
                )
                open_char = None
                expected_close = None
                start_idx = -1

    if expected_close is not None:
        raise MalformedQuoteError("Input contains unbalanced quotation marks.")

    return tuple(spans)


def mask_quoted_segments(text: str) -> tuple[str, tuple[QuotedSpan, ...]]:
    """Replace quoted segments with reversible offset placeholders."""
    spans = extract_quoted_spans(text)
    if not spans:
        return text, ()
    parts: list[str] = []
    cursor = 0
    for idx, sp in enumerate(spans):
        parts.append(text[cursor : sp.start_offset])
        parts.append(f"{_MASK_PREFIX}{idx}__")
        cursor = sp.end_offset
    parts.append(text[cursor:])
    return "".join(parts), spans


def unmask_text(text: str, spans: tuple[QuotedSpan, ...], *, unwrap_single_outer: bool = False) -> str:
    """Restore masked placeholders back to exact original text (or inner literal payload)."""
    out = text
    for idx, sp in enumerate(spans):
        token = f"{_MASK_PREFIX}{idx}__"
        replacement = sp.literal_value if unwrap_single_outer and out.strip() == token else sp.raw_with_quotes
        out = out.replace(token, replacement)
    return out


def extract_single_literal(token_or_phrase: str, spans: tuple[QuotedSpan, ...]) -> str:
    """Extract the exact unquoted literal text if a token refers to a QuotedSpan."""
    s = token_or_phrase.strip()
    for idx, sp in enumerate(spans):
        token = f"{_MASK_PREFIX}{idx}__"
        if s == token:
            return sp.literal_value
    restored = unmask_text(s, spans, unwrap_single_outer=False).strip()
    if len(restored) >= 2:
        first, last = restored[0], restored[-1]
        if first in _QUOTE_PAIRS and last == _QUOTE_PAIRS[first]:
            return restored[1:-1]
    return restored
