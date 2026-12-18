"""Multilingual Hindi/Hinglish/English reference parser (Phase 09 Part 9.3)."""

from __future__ import annotations

import re

from niko.agent.context.models import FollowUpCategory, ParsedReference

_ORDINAL_WORDS: dict[str, int] = {
    "first": 1,
    "1st": 1,
    "pehli": 1,
    "pahli": 1,
    "pehla": 1,
    "पहली": 1,
    "पहला": 1,
    "second": 2,
    "2nd": 2,
    "doosri": 2,
    "dusri": 2,
    "doosra": 2,
    "dusra": 2,
    "दूसरा": 2,
    "दूसरी": 2,
    "third": 3,
    "3rd": 3,
    "teesri": 3,
    "tisri": 3,
    "teesra": 3,
    "तीसरी": 3,
    "तीसरा": 3,
    "fourth": 4,
    "4th": 4,
    "chauthi": 4,
    "chautha": 4,
    "चौथी": 4,
    "fifth": 5,
    "5th": 5,
    "paanchvi": 5,
    "panchvi": 5,
    "पांचवीं": 5,
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "एक": 1,
    "दो": 2,
    "तीन": 3,
    "चार": 4,
    "पांच": 5,
}

_LAST_WORDS = ("last", "aakhiri", "akhiri", "aakhri", "आखिरी")
_NEXT_WORDS = ("next", "agli", "agla", "अगली", "अगला")
_PREV_WORDS = ("previous", "prev", "pichhli", "pichli", "pichhla", "पिछली", "पिछला")

_RESET_RE = re.compile(
    r"\b(?:clear\s+(?:current\s+)?context|forget\s+previous\s+search|pichli\s+search\s+bhool\s+jao|"
    r"context\s+clear\s+karo|start\s+fresh)\b",
    re.IGNORECASE,
)
_FALSE_POSITIVE_SEARCH_RE = re.compile(
    r"\b(?:next\.js|first\s+aid|first\s+program|second\s+hand|last\s+of\s+us)\b",
    re.IGNORECASE,
)
_NEGATION_RE = re.compile(r"\b(?:mat|don't|do\s+not|not|nahi|nahin)\b|मत|नहीं", re.IGNORECASE)
_CORRECTION_RE = re.compile(
    r"^(?:nahi|nahin|no|not\s+the\s+\w+\s+one|woh\s+nahi|नहीं)\s*[, ]\s*(.+)$",
    re.IGNORECASE,
)
_SAME_QUERY_RE = re.compile(
    r"\b(?:wahi|same\s+query|search\s+that\s+again|same\s+thing|dobara\s+search)\b|वही",
    re.IGNORECASE,
)
_APP_CONT_RE = re.compile(
    r"\b(?:usmein|usme|usi\s+application\s+mein|us\s+application\s+mein|that\s+window|usko\s+band)\b",
    re.IGNORECASE,
)
_DEICTIC_RE = re.compile(
    r"\b(?:isko|usko|that\s+one|this\s+one|ye\s+wala|wo\s+wala|woh\s+wali)\b|इसको|उसको|"
    r"\b(?:woh|wo|us)\b.*\b(?:wali|wala|video|result|tutorial|creator)\b",
    re.IGNORECASE,
)
_NUM_ORDINAL_RE = re.compile(
    r"\b(?:number|result|नंबर)\s+(-?\d+)\b",
    re.IGNORECASE,
)


def _detect_target_type(text: str) -> str:
    low = text.lower()
    if "tab" in low:
        return "tab"
    if "window" in low:
        return "window"
    if "video" in low:
        return "video"
    if "result" in low or "wali" in low or "wala" in low or "one" in low:
        return "result"
    return ""


def _detect_action_verb(text: str) -> str:
    low = text.lower()
    if any(w in low for w in ("play", "chalao")):
        return "play"
    if any(w in low for w in ("open", "kholo")):
        return "open"
    if any(w in low for w in ("close", "band")):
        return "close"
    if any(w in low for w in ("type", "likho", "write")):
        return "type"
    if any(w in low for w in ("search", "khojo")):
        return "search"
    return ""


def parse_contextual_reference(text: str) -> ParsedReference:
    """Parse multilingual follow-up references without misclassifying independent searches."""
    cleaned = " ".join(text.split()).strip()
    if not cleaned:
        return ParsedReference(category=FollowUpCategory.AMBIGUOUS_OR_UNSUPPORTED, ambiguous_reason="Empty input.")

    if _RESET_RE.search(cleaned):
        return ParsedReference(
            category=FollowUpCategory.CONTEXT_RESET,
            action_verb="clear",
            is_reset=True,
        )

    # Guard against literal search phrases like "Search Python first program" or "Next.js tutorial search karo"
    if _FALSE_POSITIVE_SEARCH_RE.search(cleaned) or (
        re.search(r"\b(?:search|khojo)\b", cleaned, re.IGNORECASE) and not _SAME_QUERY_RE.search(cleaned)
    ):
        return ParsedReference(category=FollowUpCategory.INDEPENDENT_COMMAND)

    # Handle corrections like "Nahi, pehli nahi, doosri wali" or "Not the first one, the third one"
    is_correction = False
    work_text = cleaned
    corr_match = _CORRECTION_RE.match(cleaned)
    if corr_match:
        is_correction = True
        tail = corr_match.group(1).strip()
        # If tail still has "<X> nahi, <Y>", keep the part after the last "nahi,"
        parts = re.split(r"\b(?:nahi|nahin|not)\b\s*[, ]\s*", tail, flags=re.IGNORECASE)
        work_text = parts[-1].strip() if parts else tail

    # Negation check on non-correction commands (e.g. "Doosri video mat chalao", "Usko close mat karna")
    negated = False
    if not is_correction and _NEGATION_RE.search(work_text):
        # Allow "Next tab nahi, next video" correction pattern
        if re.search(r"\bnahi\s*,\s*(?:next|pehli|doosri|teesri)\b", work_text, re.IGNORECASE):
            is_correction = True
            work_text = re.split(r"\bnahi\s*,\s*", work_text, flags=re.IGNORECASE)[-1].strip()
        else:
            negated = True

    target_type = _detect_target_type(work_text)
    action_verb = _detect_action_verb(work_text)

    # Safe query reuse: "Wahi Google par search karo"
    if _SAME_QUERY_RE.search(work_text):
        dest = ""
        if "google" in work_text.lower():
            dest = "google"
        elif "youtube" in work_text.lower():
            dest = "youtube"
        return ParsedReference(
            category=FollowUpCategory.SAFE_QUERY_REUSE,
            destination_service=dest,
            action_verb="search",
            negated=negated,
        )

    # Application continuation: "Ab usmein hello world likho" / "Ab usko band kar do"
    if _APP_CONT_RE.search(work_text):
        payload = ""
        m_type = re.search(r"(?:usmein|usme|mein)\s+(.+?)\s+(?:likho|type|write)$", work_text, re.IGNORECASE)
        if m_type:
            payload = m_type.group(1).strip().strip("\"'")
            action_verb = "type"
        return ParsedReference(
            category=FollowUpCategory.APPLICATION_CONTINUATION,
            action_verb=action_verb or "continue",
            payload_text=payload,
            negated=negated,
            target_type=target_type or "app",
        )

    # Numeric ordinal: "Result number 2", "number -1", "नंबर दो"
    num_m = _NUM_ORDINAL_RE.search(work_text)
    if num_m:
        num = int(num_m.group(1))
        if num <= 0:
            return ParsedReference(
                category=FollowUpCategory.ORDINAL_FOLLOWUP,
                ordinal=num,
                invalid_ordinal=True,
                target_type=target_type or "result",
                action_verb=action_verb or "open",
                negated=negated,
                is_correction=is_correction,
            )
        return ParsedReference(
            category=FollowUpCategory.CORRECTION_FOLLOWUP if is_correction else FollowUpCategory.ORDINAL_FOLLOWUP,
            ordinal=num,
            target_type=target_type or "result",
            action_verb=action_verb or "open",
            negated=negated,
            is_correction=is_correction,
        )

    # Word ordinals (split on whitespace so Devanagari vowel signs stay intact)
    tokens = [t.strip(".,!?;:\"'()[]") for t in work_text.lower().split() if t.strip(".,!?;:\"'()[]")]
    for tok in tokens:
        if tok in _ORDINAL_WORDS:
            return ParsedReference(
                category=FollowUpCategory.CORRECTION_FOLLOWUP if is_correction else FollowUpCategory.ORDINAL_FOLLOWUP,
                ordinal=_ORDINAL_WORDS[tok],
                target_type=target_type or "result",
                action_verb=action_verb or "open",
                negated=negated,
                is_correction=is_correction,
            )
        if tok in _LAST_WORDS:
            return ParsedReference(
                category=FollowUpCategory.CORRECTION_FOLLOWUP if is_correction else FollowUpCategory.ORDINAL_FOLLOWUP,
                is_last=True,
                target_type=target_type or "result",
                action_verb=action_verb or "open",
                negated=negated,
                is_correction=is_correction,
            )

    # Relative selection: next / previous
    for tok in tokens:
        if tok in _NEXT_WORDS:
            return ParsedReference(
                category=FollowUpCategory.RELATIVE_SELECTION_FOLLOWUP,
                relative_delta=1,
                target_type=target_type or "result",
                action_verb=action_verb or "open",
                negated=negated,
                is_correction=is_correction,
            )
        if tok in _PREV_WORDS:
            return ParsedReference(
                category=FollowUpCategory.RELATIVE_SELECTION_FOLLOWUP,
                relative_delta=-1,
                target_type=target_type or "result",
                action_verb=action_verb or "open",
                negated=negated,
                is_correction=is_correction,
            )

    # Deictic: "Isko kholo", "Usko band karo"
    if _DEICTIC_RE.search(work_text):
        return ParsedReference(
            category=FollowUpCategory.DEICTIC_FOLLOWUP,
            target_type=target_type or "target",
            action_verb=action_verb or "open",
            negated=negated,
        )

    return ParsedReference(category=FollowUpCategory.INDEPENDENT_COMMAND)
