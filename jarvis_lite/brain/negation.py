"""Literal-aware negation and unsupported compound-command detection."""

from __future__ import annotations

import re
from dataclasses import dataclass

_NEGATION_PREFIX_RE = re.compile(
    r"^(?:do\s+not|don't|dont|never|mat|nahi|nahin|na|मत|नहीं)\s+",
    re.IGNORECASE,
)

_NEGATION_VERB_BOUND_RE = re.compile(
    r"(?:\b(?:mat\s+(?:karo|kar|karna|kholo|khol|kholna|band\s+karo|band\s+karna|chalao|chalana|likho|likhna|banao|banana|badlo|badalna|badhao|badhana|ghatao|ghatana|kam\s+karo|kam\s+karna|mute\s+karo|unmute\s+karo|roko|dhundo|khojo|dabao|click\s+karo|press\s+karo)"
    r"|nahi\s+karna|nahin\s+karna|band\s+mat\s+(?:karo|karna)|open\s+mat\s+(?:karo|karna)|delete\s+mat\s+(?:karo|karna)|rename\s+mat\s+(?:karo|karna)|minimize\s+mat\s+(?:karo|karna)|pause\s+mat\s+(?:karo|karna))\b"
    r"|मत\s*(?:खोलो|खोलना|बंद\s*करो|बंद\s*करना|करो|करना|लिखो|लिखना|बढ़ाओ|बढ़ाना|कम\s*करो|कम\s*करना|घटाओ|घटाना|रोको|चलाओ|चलाना|खोजो|ढूंढो|बनाओ|बनाना|दबाओ|बदलो|बदलना)"
    r"|बंद\s*मत\s*(?:करो|करना)|नहीं\s*करना)",
    re.IGNORECASE,
)

_CONFLICTING_RE = re.compile(
    r"\b(?:wait\s+no|actually\s+no|nahi\s+ruko|cancel\s+that|instead\s+(?:don't|do\s+not))\b",
    re.IGNORECASE,
)

_ACTION_VERB_ANY = (
    r"(?:open|launch|start|close|minimize|maximize|restore|focus|move|resize|snap|search|find|"
    r"shut\s*down|shutdown|restart|sleep|lock|type|write|append|replace|click|create|make|play|pause|"
    r"mute|unmute|reload|exit|clear|delete|remove|erase|rename|upload|send|extract|run|"
    r"kholo|khol\s+do|band\s+karo|chalao|likho|banao|dhundo|khojo|badhao|ghatao|"
    r"खोलो|बंद\s*करो|चलाओ|लिखो|बनाओ|खोजो|ढूंढो)"
)

_COMPOUND_OPERATOR_RE = re.compile(
    rf"(?:\s+(?:and\s+then|then)\s+|&&|\|\||;|\s+(?:and|aur|और)\s+{_ACTION_VERB_ANY}\b)",
    re.IGNORECASE,
)

_MULTI_CLAUSE_CONJ_RE = re.compile(r"\s+(?:and|aur|और)\s+", re.IGNORECASE)
_VERB_CHECK_RE = re.compile(rf"\b{_ACTION_VERB_ANY}\b", re.IGNORECASE)
_MULTI_APP_OPEN_RE = re.compile(
    r"^(?:open|launch|start|close|minimize|maximize)\s+\S+\s+(?:and|aur|और)\s+\S+$",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class SafetyClassification:
    is_negated: bool = False
    is_conflicting_correction: bool = False
    is_compound: bool = False
    reason: str | None = None
    error_code: str | None = None


def classify_unquoted_safety(masked_command: str) -> SafetyClassification:
    """Inspect ONLY unquoted command structure for negation, self-correction, or chaining."""
    text = " ".join(masked_command.strip().split())
    if not text:
        return SafetyClassification()

    if _CONFLICTING_RE.search(text):
        return SafetyClassification(
            is_conflicting_correction=True,
            reason="Instruction contains a conflicting negation or correction; please state clearly what action you want.",
            error_code="CONFLICTING_INSTRUCTION",
        )

    if _NEGATION_PREFIX_RE.match(text) or _NEGATION_VERB_BOUND_RE.search(text):
        return SafetyClassification(
            is_negated=True,
            reason="Negated instruction detected; no action will be proposed or executed.",
            error_code="NEGATED_COMMAND",
        )

    if _COMPOUND_OPERATOR_RE.search(text) or _MULTI_APP_OPEN_RE.match(text):
        return SafetyClassification(
            is_compound=True,
            reason="Compound or multi-action requests are not supported directly yet (flexible planning belongs to Phase 09).",
            error_code="COMPOUND_COMMAND_UNSUPPORTED",
        )

    m_conj = _MULTI_CLAUSE_CONJ_RE.search(text)
    if m_conj:
        left = text[: m_conj.start()].strip()
        right = text[m_conj.end() :].strip()
        if _VERB_CHECK_RE.search(left) and _VERB_CHECK_RE.search(right):
            return SafetyClassification(
                is_compound=True,
                reason="Compound or multi-action requests are not supported directly yet (flexible planning belongs to Phase 09).",
                error_code="COMPOUND_COMMAND_UNSUPPORTED",
            )

    return SafetyClassification()
