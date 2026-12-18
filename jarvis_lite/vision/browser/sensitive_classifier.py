"""Sensitive web field classification and untrusted webpage text sanitization."""

from __future__ import annotations

from jarvis_lite.vision.models import PrivacyClassification

_SENSITIVE_AUTOCOMPLETE = frozenset(
    {
        "current-password",
        "new-password",
        "one-time-code",
        "cc-number",
        "cc-csc",
        "cc-exp",
        "cc-exp-month",
        "cc-exp-year",
        "cc-name",
    }
)

_SENSITIVE_KEYWORDS = (
    "password",
    "passcode",
    "secret",
    "token",
    "otp",
    "credit card",
    "cvv",
    "pin",
    "api_key",
    "apikey",
)


def classify_web_element_privacy(
    *,
    tag_name: str,
    input_type: str = "",
    role: str = "",
    autocomplete: str = "",
    is_contenteditable: bool = False,
    dom_id: str = "",
    test_id: str = "",
    name_attr: str = "",
) -> PrivacyClassification:
    """Classify web DOM node privacy BEFORE retaining labels or text."""
    tag = (tag_name or "").lower()
    itype = (input_type or "").lower()
    ac = (autocomplete or "").lower().strip()
    r = (role or "").lower()

    if itype in {"password", "hidden"}:
        return PrivacyClassification.SENSITIVE_PASSWORD_OMITTED
    if ac in _SENSITIVE_AUTOCOMPLETE:
        return PrivacyClassification.SENSITIVE_PASSWORD_OMITTED
    ident_blob = f"{dom_id} {test_id} {name_attr}".lower()
    if any(kw in ident_blob for kw in _SENSITIVE_KEYWORDS):
        return PrivacyClassification.SENSITIVE_PASSWORD_OMITTED
    if is_contenteditable or tag == "textarea":
        return PrivacyClassification.RESTRICTED_TEXT_REDACTED
    if tag == "input" and itype in {"text", "email", "tel", "search", "url", ""}:
        return PrivacyClassification.RESTRICTED_TEXT_REDACTED
    if r in {"textbox", "searchbox"}:
        return PrivacyClassification.RESTRICTED_TEXT_REDACTED
    return PrivacyClassification.PUBLIC_CHROME


def sanitize_web_text(
    raw_text: str,
    *,
    privacy: PrivacyClassification,
    max_chars: int = 300,
) -> str:
    if privacy == PrivacyClassification.SENSITIVE_PASSWORD_OMITTED:
        return "[REDACTED_SENSITIVE_WEB_FIELD]"
    if privacy == PrivacyClassification.RESTRICTED_TEXT_REDACTED:
        return "[REDACTED_EDITABLE_WEB_FIELD]"
    if privacy == PrivacyClassification.PROTECTED_BRANCH_OMITTED:
        return "[OMITTED_PROTECTED_WEB_BRANCH]"
    clean = " ".join((raw_text or "").split())
    if len(clean) > max_chars:
        return clean[: max_chars - 3] + "..."
    return clean
