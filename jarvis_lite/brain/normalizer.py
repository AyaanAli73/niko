"""Semantic command normalization preserving immutable original_text and literals."""

from __future__ import annotations

import re
import unicodedata

from jarvis_lite.brain.literal_parser import MalformedQuoteError, mask_quoted_segments, unmask_text
from jarvis_lite.brain.models import NormalizedCommand
from jarvis_lite.brain.tokenizer import tokenize_with_spans

DEFAULT_MAX_INPUT_CHARACTERS = 4096

# Reject null bytes and ASCII control chars outside \n/\r/\t (newlines preserved only inside quotes)
_DISALLOWED_CTL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_UNQUOTED_LINEBREAK_RE = re.compile(r"[\r\n\t]")
_ASSISTANT_PREFIX_RE = re.compile(
    r"^(?:hey\s+jarvis|hello\s+jarvis|hi\s+jarvis|jarvis|हे\s+जार्विस|जार्विस)\s*[,:]?\s+(.+)$",
    re.IGNORECASE,
)
_LEADING_POLITE_RE = re.compile(r"^(?:please|kindly|zara|bhai|कृपया|ज़रा)\s+(.+)$", re.IGNORECASE)
_TRAILING_POLITE_RE = re.compile(r"^(.+?)\s+(?:please|kindly|bhai|ji|भाई|जी)$", re.IGNORECASE)
_DRY_RUN_RE = re.compile(r"(?:^|\s)--dry-run(?=\s|$)", re.IGNORECASE)


class CommandNormalizationError(ValueError):
    """Raised when input validation fails before deterministic rule evaluation."""

    def __init__(self, message: str, error_code: str) -> None:
        super().__init__(message)
        self.error_code = error_code


def normalize_for_routing(
    raw_text: str,
    *,
    max_input_characters: int = DEFAULT_MAX_INPUT_CHARACTERS,
    max_tokens: int = 512,
    locale_hint: str = "hinglish",
    known_aliases: frozenset[str] = frozenset(),
    allow_quoted_newlines: bool = True,
) -> NormalizedCommand:
    """Validate and normalize command grammar while preserving literal quoted payloads intact."""
    if not isinstance(raw_text, str):
        raise CommandNormalizationError("Input must be a string.", "INVALID_TYPE")
    if len(raw_text) > max_input_characters:
        raise CommandNormalizationError(
            f"Input exceeds maximum allowed length of {max_input_characters} characters.",
            "INPUT_TOO_LONG",
        )
    if _DISALLOWED_CTL_RE.search(raw_text):
        raise CommandNormalizationError(
            "Input contains unsupported control characters.",
            "UNSUPPORTED_CONTROL_CHARS",
        )
    if not raw_text.strip():
        raise CommandNormalizationError("Input is empty.", "EMPTY_INPUT")

    try:
        masked_raw, quoted_spans = mask_quoted_segments(raw_text)
    except MalformedQuoteError as exc:
        raise CommandNormalizationError(str(exc), exc.error_code) from exc

    # Reject raw unquoted newlines/tabs so shell lines remain single structured utterances
    if _UNQUOTED_LINEBREAK_RE.search(masked_raw) and not allow_quoted_newlines:
        raise CommandNormalizationError(
            "Input contains unsupported control characters or line breaks.",
            "UNSUPPORTED_CONTROL_CHARS",
        )
    if "\n" in masked_raw or "\r" in masked_raw:
        raise CommandNormalizationError(
            "Input contains unsupported unquoted line breaks.",
            "UNSUPPORTED_CONTROL_CHARS",
        )

    # Collapse whitespace strictly OUTSIDE quoted segments
    masked_nfkc = unicodedata.normalize("NFKC", masked_raw)
    masked_clean = " ".join(masked_nfkc.split())
    warnings: list[str] = []

    dry_run = False
    if _DRY_RUN_RE.search(masked_clean):
        dry_run = True
        masked_clean = " ".join(_DRY_RUN_RE.sub(" ", masked_clean).split())

    assistant_prefix: str | None = None
    m_pref = _ASSISTANT_PREFIX_RE.match(masked_clean)
    if m_pref:
        rem = m_pref.group(1).strip()
        if rem:
            assistant_prefix = masked_clean[: m_pref.start(1)].strip(" ,:")
            masked_clean = rem

    # Strip trailing sentence punctuation outside quotes (? ! . । ॥ excluding ..)
    while masked_clean and masked_clean[-1] in {"?", "!", ".", "\u0964", "\u0965"} and not masked_clean.endswith(".."):
        masked_clean = masked_clean[:-1].rstrip()

    # Strip leading/trailing politeness particles only in valid command boundary positions
    for _ in range(2):
        lp = _LEADING_POLITE_RE.match(masked_clean)
        if lp and lp.group(1).strip():
            masked_clean = lp.group(1).strip()
            continue
        tp = _TRAILING_POLITE_RE.match(masked_clean)
        if tp and tp.group(1).strip():
            masked_clean = tp.group(1).strip()
            continue
        break

    # Strip trailing sentence punctuation outside quotes again if uncovered after trailing politeness
    while masked_clean and masked_clean[-1] in {"?", "!", ".", "\u0964", "\u0965"} and not masked_clean.endswith(".."):
        masked_clean = masked_clean[:-1].rstrip()

    cmd_rep = unmask_text(masked_clean, quoted_spans, unwrap_single_outer=False)
    tokens = tokenize_with_spans(
        raw_text,
        quoted_spans=quoted_spans,
        known_aliases=known_aliases,
        max_tokens=max_tokens,
    )

    return NormalizedCommand(
        original_text=raw_text,
        command_representation=cmd_rep,
        masked_representation=masked_clean,
        quoted_literals=quoted_spans,
        assistant_prefix=assistant_prefix,
        locale_hint=locale_hint,
        dry_run=dry_run,
        tokens=tokens,
        warnings=tuple(warnings),
    )
