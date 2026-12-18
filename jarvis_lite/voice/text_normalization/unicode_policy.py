"""Unicode normalization, privacy secret redaction, & protected-span detection for speech output."""

from __future__ import annotations

import re
import unicodedata
from urllib.parse import urlparse

from jarvis_lite.voice.synthesis.errors import TtsError
from jarvis_lite.voice.text_normalization.models import SpeechPrivacyStatus, TextSpan

_DEVANAGARI_DIGITS_MAP = str.maketrans("०१२३४५६७८९", "0123456789")
_DEVANAGARI_RE = re.compile(r"[\u0900-\u097F]")
_SSML_MARKUP_RE = re.compile(
    r"<\s*(?:/\s*)?(?:speak|voice|prosody|break|say-as|phoneme|sub|audio|emphasis|\?xml|script)\b[^>]*>",
    re.IGNORECASE,
)
_CTRL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")

# Sensitive credential / token patterns (must never be auto-spoken verbatim)
_SENSITIVE_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "sensitive_kv",
        re.compile(
            r"\b(?:password|passphrase|passwd|api[_-]?key|secret[_-]?key|access[_-]?token|auth[_-]?token|bearer|otp|pin)"
            r"(?:\s*(?:is|=|:)\s*|\s+)([A-Za-z0-9!@#$%^&*._\-+/=]{3,})",
            re.IGNORECASE,
        ),
    ),
    ("sensitive_bearer", re.compile(r"\bBearer\s+[A-Za-z0-9._\-]{8,}\b")),
    ("sensitive_prefix_token", re.compile(r"\b(?:sk|pk|ghp|hf|AIza)[_-]?[A-Za-z0-9_\-]{10,}\b")),
    ("sensitive_aadhaar", re.compile(r"\b\d{4}[\s\-]\d{4}[\s\-]\d{4}\b")),
)

_PROTECTED_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("url", re.compile(r"https?://[^\s<>\"']+", re.IGNORECASE)),
    ("email", re.compile(r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b")),
    ("windows_path", re.compile(r"(?:[A-Za-z]:\\(?:[^\s\"'<>|*?]+)|\\\\[^\s\\]+\\[^\s]+)")),
    ("code_backtick", re.compile(r"`[^`\r\n]{1,120}`")),
    ("tech_symbol", re.compile(r"(?<!\w)(?:C\+\+|C#|\.NET)(?!\w)", re.IGNORECASE)),
    (
        "filename",
        re.compile(
            r"\b[A-Za-z0-9_\-]+(?:\.[A-Za-z0-9_\-]+)*\.(?:pdf|txt|py|json|toml|md|exe|dll|docx|xlsx|csv|log|html|css|js|onnx|bin|wav)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "ipv4",
        re.compile(r"\b(?:25[0-5]|2[0-4]\d|[01]?\d?\d)(?:\.(?:25[0-5]|2[0-4]\d|[01]?\d?\d)){3}\b"),
    ),
    ("version", re.compile(r"(?<!\d)\d+(?:\.\d+){2,3}(?!\d)")),
    ("quoted_literal", re.compile(r"\"[^\"\r\n]{1,120}\"|'[^'\r\n]{1,120}'")),
)


def normalize_devanagari_digits(text: str) -> str:
    return (text or "").translate(_DEVANAGARI_DIGITS_MAP)


def contains_devanagari(text: str) -> bool:
    return bool(_DEVANAGARI_RE.search(text or ""))


def validate_and_nfc_text(
    text: str,
    *,
    max_input_characters: int = 500,
    allow_ssml_or_xml: bool = False,
) -> str:
    """Validate bounded speech text, reject SSML/control injection, and normalize NFC cleanly."""
    if not isinstance(text, str):
        raise TtsError("TTS_SYNTHESIS_FAILED", "Speech text must be a string.")
    if _CTRL_CHARS_RE.search(text):
        raise TtsError("TTS_SYNTHESIS_FAILED", "Control characters are rejected inside speech input.")
    if not allow_ssml_or_xml and _SSML_MARKUP_RE.search(text):
        raise TtsError(
            "TTS_SYNTHESIS_FAILED",
            "SSML/XML markup injection rejected ([voice.tts].allow_ssml_or_xml = false).",
        )
    cleaned = unicodedata.normalize("NFC", text).strip()
    if not cleaned:
        raise TtsError("TTS_SYNTHESIS_FAILED", "Cannot normalize empty speech text.")
    if len(cleaned) > max_input_characters:
        raise TtsError(
            "TTS_INPUT_TOO_LONG",
            f"TTS input length {len(cleaned)} exceeds limit {max_input_characters} (silent truncation disallowed).",
        )
    return cleaned


def _format_protected_placeholder(kind: str, raw: str, *, allow_read_verbatim: bool, lang_hi: bool) -> str:
    if kind.startswith("sensitive_"):
        return "संवेदनशील जानकारी छुपाई गई है" if lang_hi else "redacted sensitive value"
    if kind == "url":
        parsed = urlparse(raw)
        host = (parsed.hostname or raw).replace(".", " dot ")
        if allow_read_verbatim:
            return raw.replace("://", " colon slash slash ").replace("/", " slash ").replace(".", " dot ")
        return f"{parsed.hostname or 'website'} का लिंक" if lang_hi else f"link to {host}"
    if kind == "email":
        if allow_read_verbatim:
            return raw.replace("@", " at ").replace(".", " dot ")
        return "ईमेल पता" if lang_hi else "email address"
    if kind == "windows_path":
        leaf = raw.rstrip("\\").rsplit("\\", 1)[-1]
        if allow_read_verbatim:
            return raw
        return f"फ़ाइल पथ {leaf}" if lang_hi else "file path"
    if kind == "filename":
        return raw  # Passed onward so extension (e.g. .pdf) stays bounded without breaking Report_2026
    if kind == "code_backtick":
        inner = raw.strip("`").strip()
        if allow_read_verbatim:
            return inner
        return "कोड स्निपेट" if lang_hi else "code snippet"
    return raw


def classify_and_scan_protected_spans(
    text: str,
    *,
    preserve_sensitive_values: bool = False,
    allow_read_verbatim: bool = False,
    hindi_preference: bool = False,
) -> tuple[SpeechPrivacyStatus, tuple[TextSpan, ...]]:
    """Detect sensitive values and protected spans using deterministic non-overlapping precedence."""
    occupied: list[tuple[int, int]] = []
    spans: list[TextSpan] = []
    privacy_status = SpeechPrivacyStatus.CLEAR

    def _overlaps(s: int, e: int) -> bool:
        return any(not (e <= os or s >= oe) for os, oe in occupied)

    if not preserve_sensitive_values:
        for kind, pat in _SENSITIVE_PATTERNS:
            for m in pat.finditer(text):
                s, e = m.span()
                if _overlaps(s, e):
                    continue
                occupied.append((s, e))
                privacy_status = SpeechPrivacyStatus.REDACTED
                spans.append(
                    TextSpan(
                        start=s,
                        end=e,
                        kind=kind,
                        raw_text=text[s:e],
                        reason="Sensitive credential or personal secret redacted from speech output.",
                        spoken_placeholder=_format_protected_placeholder(
                            kind, text[s:e], allow_read_verbatim=False, lang_hi=hindi_preference
                        ),
                    )
                )

    for kind, pat in _PROTECTED_PATTERNS:
        for m in pat.finditer(text):
            s, e = m.span()
            if _overlaps(s, e):
                continue
            occupied.append((s, e))
            spans.append(
                TextSpan(
                    start=s,
                    end=e,
                    kind=kind,
                    raw_text=text[s:e],
                    reason=f"Protected {kind} span.",
                    spoken_placeholder=_format_protected_placeholder(
                        kind, text[s:e], allow_read_verbatim=allow_read_verbatim, lang_hi=hindi_preference
                    ),
                )
            )

    spans.sort(key=lambda sp: sp.start)
    return privacy_status, tuple(spans)
