"""Shared deterministic argument and literal extraction helpers."""

from __future__ import annotations

from jarvis_lite.brain.literal_parser import extract_single_literal, unmask_text
from jarvis_lite.brain.models import NormalizedCommand


def restore_literal_argument(token: str, cmd: NormalizedCommand, *, unwrap_single_outer: bool = True) -> str:
    """Restore an extracted masked token back into the user's exact literal payload."""
    cleaned = token.strip()
    if not cleaned:
        return ""
    if unwrap_single_outer:
        unwrapped = extract_single_literal(cleaned, cmd.quoted_literals)
        return unwrapped
    return unmask_text(cleaned, cmd.quoted_literals, unwrap_single_outer=False).strip()


def detect_script_locale(text: str) -> str:
    """Detect whether an instruction is English, Devanagari Hindi, or Romanized Hinglish."""
    if any("\u0900" <= ch <= "\u097f" for ch in text):
        return "hi"
    hinglish_markers = {
        "kholo",
        "khol",
        "karo",
        "kar",
        "banao",
        "dhundo",
        "khojo",
        "chalao",
        "likho",
        "dikhao",
        "batao",
        "badhao",
        "ghatao",
        "kam",
        "mein",
        "par",
        "pe",
        "se",
        "ke",
        "ki",
        "ka",
        "naam",
        "awaaz",
        "pehla",
        "pehli",
        "dusra",
        "dusri",
        "teesra",
        "teesri",
        "chalis",
        "pachas",
        "band",
        "roko",
        "mat",
        "nahi",
        "nahin",
        "hai",
        "kitne",
        "kitni",
        "naye",
        "naya",
        "woh",
    }
    words = {w.strip(".,?!\"'").lower() for w in text.split()}
    if words & hinglish_markers:
        return "hinglish"
    return "en"
