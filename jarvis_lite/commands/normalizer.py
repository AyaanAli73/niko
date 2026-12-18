"""Input validation and Unicode/multilingual text normalization."""

from __future__ import annotations

import re
import unicodedata

from jarvis_lite.commands.errors import CommandInputError

DEFAULT_MAX_INPUT_LENGTH = 4096

_CONTROL_CHAR_RE = re.compile(r"[\x00-\x1f\x7f]")
_ASSISTANT_PREFIX_RE = re.compile(
    r"^(?:hey\s+jarvis|hello\s+jarvis|hi\s+jarvis|jarvis|हे\s+जार्विस|जार्विस)\s*[,:]?\s+(.+)$",
    re.IGNORECASE,
)


def _has_unbalanced_quotes(text: str) -> bool:
    in_single = False
    in_double = False
    for idx, ch in enumerate(text):
        if ch == '"' and not in_single:
            in_double = not in_double
        elif ch == "'" and not in_double:
            # Treat word-internal apostrophes (e.g. "Don't", "Python's") as literal text, not delimiter quotes
            prev_alnum = idx > 0 and text[idx - 1].isalnum()
            next_alnum = idx + 1 < len(text) and text[idx + 1].isalnum()
            if not in_single and prev_alnum and next_alnum:
                continue
            in_single = not in_single
    return in_single or in_double


def validate_raw_input(
    text: str,
    *,
    max_length: int = DEFAULT_MAX_INPUT_LENGTH,
) -> str:
    """Validate raw user input before normalization and routing."""
    if not isinstance(text, str):
        raise CommandInputError("Input must be a string.", error_code="INVALID_TYPE")

    if len(text) > max_length:
        raise CommandInputError(
            f"Input exceeds maximum allowed length of {max_length} characters.",
            error_code="INPUT_TOO_LONG",
        )

    if _CONTROL_CHAR_RE.search(text):
        raise CommandInputError(
            "Input contains unsupported control characters or line breaks.",
            error_code="UNSUPPORTED_CONTROL_CHARS",
        )

    stripped = text.strip()
    if not stripped:
        raise CommandInputError("Input is empty.", error_code="EMPTY_INPUT")

    if _has_unbalanced_quotes(stripped):
        raise CommandInputError(
            "Input contains unbalanced quotation marks.",
            error_code="UNBALANCED_QUOTES",
        )

    return stripped


def normalize_input(
    text: str,
    *,
    max_length: int = DEFAULT_MAX_INPUT_LENGTH,
) -> str:
    """Normalize validated text for deterministic command matching while preserving arguments."""
    cleaned = validate_raw_input(text, max_length=max_length)
    cleaned = unicodedata.normalize("NFKC", cleaned)

    # Collapse repeated spaces outside quotes without altering backslashes or quoted text
    tokens: list[str] = []
    current: list[str] = []
    quote_char: str | None = None
    for ch in cleaned:
        if quote_char:
            current.append(ch)
            if ch == quote_char:
                quote_char = None
        elif ch in {'"', "'"}:
            quote_char = ch
            current.append(ch)
        elif ch.isspace():
            if current:
                tokens.append("".join(current))
                current = []
        else:
            current.append(ch)
    if current:
        tokens.append("".join(current))

    normalized = " ".join(tokens)

    # Strip assistant-name prefix only when followed by an actual command
    match = _ASSISTANT_PREFIX_RE.match(normalized)
    if match:
        remainder = match.group(1).strip()
        if remainder:
            normalized = remainder

    # Strip trailing sentence punctuation (? ! .) when not inside quotes
    if normalized and normalized[-1] in {"?", "!", "."} and not normalized.endswith(".."):
        normalized = normalized[:-1].rstrip()

    return normalized
