"""Multilingual (English, Hindi, Hinglish) target-request parser and reviewed aliases."""

from __future__ import annotations

import re
import threading
import uuid

from jarvis_lite.vision.targeting.models import TargetRequest

# Reviewed bidirectional equivalence groups (never conflates Save with Save As, or Delete with Remove).
REVIEWED_ALIAS_GROUPS: tuple[tuple[str, ...], ...] = (
    ("save", "सहेजें", "सेव"),
    ("open", "खोलें", "खोलो"),
    ("search", "खोजें", "सर्च"),
    ("settings", "सेटिंग्स", "सेटिंग"),
    ("cancel", "रद्द करें", "रद्द", "कैंसिल"),
    ("next", "अगला", "नेक्स्ट"),
    ("back", "वापस", "बैक"),
    ("apply", "लागू करें", "लागू", "अप्लाई"),
    ("close", "बंद करें", "बंद"),
    ("submit", "सबमिट", "जमा करें"),
)

_ALIAS_INDEX: dict[str, frozenset[str]] = {}
for _grp in REVIEWED_ALIAS_GROUPS:
    _norm_grp = frozenset(item.lower() for item in _grp)
    for _item in _norm_grp:
        _ALIAS_INDEX[_item] = _norm_grp

_ROLE_KEYWORDS: dict[str, str] = {
    "button": "BUTTON",
    "बटन": "BUTTON",
    "btn": "BUTTON",
    "link": "LINK",
    "लिंक": "LINK",
    "checkbox": "CHECKBOX",
    "चेकबॉक्स": "CHECKBOX",
    "tab": "TAB",
    "टैब": "TAB",
    "menu": "MENU_ITEM",
    "मेनू": "MENU_ITEM",
}

_NEGATION_RE = re.compile(
    r"\b(?:mat|nahi|nahin|na|don't|do not|never|avoid|sirf)\b|मत|नहीं|(?<![\u0900-\u097F])न(?![\u0900-\u097F])",
    re.IGNORECASE,
)
_REF_RE = re.compile(r"\b([EBO]\d{3,4}|T\d{3,4}|OL\d{3,4})\b", re.IGNORECASE)
_DISCOVERY_VERBS_RE = re.compile(
    r"\b(?:find|locate|show|dhundo|dhoondho|dikhao|khojo|batayein|batao)\b|ढूंढो|दिखाओ|खोजो",
    re.IGNORECASE,
)
_CLICK_VERBS_RE = re.compile(
    r"\b(?:click|press|tap|activate|dabao|dabaao|chalaao|kholo)\b|क्लिक|दबाओ|दबाएँ",
    re.IGNORECASE,
)


def expand_reviewed_aliases(label: str) -> frozenset[str]:
    """Return reviewed alias equivalents for exact label, or singleton set."""
    norm = (label or "").strip().lower()
    if not norm:
        return frozenset()
    return _ALIAS_INDEX.get(norm, frozenset({norm}))


def are_reviewed_aliases(left: str, right: str) -> bool:
    """Return True if left and right belong to the exact same reviewed alias group."""
    l_norm = (left or "").strip().lower()
    r_norm = (right or "").strip().lower()
    if not l_norm or not r_norm or l_norm == r_norm:
        return False
    return r_norm in expand_reviewed_aliases(l_norm)


def parse_target_request(
    text: str,
    *,
    session_id: str = "default",
    request_id: str = "",
    language: str = "auto",
    cancel_event: threading.Event | None = None,
) -> TargetRequest:
    """Deterministically parse natural-language EN/HI/Hinglish target requests."""
    raw = (text or "").strip()
    req_id = request_id or f"req-{uuid.uuid4().hex[:8]}"

    # Handle negated clause like: "Cancel button nahi, Apply button dhundo."
    target_clause = raw
    negated = False
    if "," in raw and _NEGATION_RE.search(raw.split(",", 1)[0]):
        target_clause = raw.split(",", 1)[1].strip()
    elif _NEGATION_RE.search(raw):
        # e.g., "Save par click mat karo." or "Sirf Save button dikhao."
        if "sirf" in raw.lower() and _DISCOVERY_VERBS_RE.search(raw):
            negated = False
        else:
            negated = True

    ref_match = _REF_RE.search(target_clause)
    selected_ref = ref_match.group(1).upper() if ref_match else ""

    is_discovery = bool(_DISCOVERY_VERBS_RE.search(target_clause)) and not bool(
        _CLICK_VERBS_RE.search(target_clause)
    )
    if "sirf" in target_clause.lower() and not _CLICK_VERBS_RE.search(target_clause):
        is_discovery = True

    if negated:
        action = "find"
        is_discovery = True
    elif "preview" in target_clause.lower():
        action = "preview"
        is_discovery = True
    elif "inspect" in target_clause.lower():
        action = "inspect"
        is_discovery = True
    elif is_discovery:
        action = "find"
    elif _CLICK_VERBS_RE.search(target_clause):
        action = "click"
    else:
        action = "find"
        is_discovery = True

    # Extract requested role if mentioned
    requested_role = ""
    lowered_tokens = re.findall(r"[\w\u0900-\u097F]+", target_clause.lower())
    for tok in lowered_tokens:
        if tok in _ROLE_KEYWORDS:
            requested_role = _ROLE_KEYWORDS[tok]
            break

    # Strip command scaffolding words cleanly while preserving literal target words
    cleaned = target_clause
    for pat in (
        r"\b(?:find|locate|show|click|press|tap|activate|preview|inspect|element|browser)\b",
        r"\b(?:par|pe|ko|wala|wali|dhundo|dhoondho|dikhao|karo|mat|sirf|nahi|the|on|in)\b",
        r"(?<![\w-])(?:button|btn|link|checkbox|tab|menu)(?![\w-])",
        r"(?:बटन|लिंक|चेकबॉक्स|टैब|मेनू|पर|को|क्लिक|करो|करें|ढूंढो|दिखाओ|खोजो|दबाओ|[.।?!,]+)",
    ):
        cleaned = re.sub(pat, " ", cleaned, flags=re.IGNORECASE)
    if selected_ref:
        cleaned = re.sub(rf"\b{re.escape(selected_ref)}\b", " ", cleaned, flags=re.IGNORECASE)
    normalized = " ".join(cleaned.split()).strip(" .।?!,")

    scope_hint = ""
    for hint_key, hint_val in (
        ("upper right", "upper_right"),
        ("upar right", "upper_right"),
        ("toolbar", "toolbar"),
        ("dialog", "dialog"),
    ):
        if hint_key in target_clause.lower():
            scope_hint = hint_val

    return TargetRequest(
        request_id=req_id,
        session_id=session_id or "default",
        requested_action=action,
        original_target_text=raw,
        normalized_target_text=normalized,
        requested_role=requested_role,
        selected_element_reference=selected_ref,
        scope_hint=scope_hint,
        language=language,
        negated=negated,
        discovery_only=is_discovery,
        require_physical_click=("physical" in raw.lower()),
        cancel_event=cancel_event,
    )
