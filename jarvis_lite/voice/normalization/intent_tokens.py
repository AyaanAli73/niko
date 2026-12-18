"""Reviewed bilingual Hindi/Hinglish/English lexical intent token lexicon."""

from __future__ import annotations

import re

from jarvis_lite.voice.normalization.models import NormalizationToken

# Multi-word phrases checked before single words using anchored regex boundaries
INTENT_LEXICON: tuple[tuple[str, str, str], ...] = (
    # phrase, intent_token, canonical_hint
    ("khol do", "OPEN", "khol do"),
    ("खोल दो", "OPEN", "khol do"),
    ("open kar do", "OPEN", "open kar do"),
    ("open karo", "OPEN", "open karo"),
    ("chalu karo", "OPEN", "chalu karo"),
    ("kholo", "OPEN", "kholo"),
    ("खोलो", "OPEN", "खोलो"),
    ("open", "OPEN", "open"),
    ("launch", "OPEN", "launch"),
    ("start", "OPEN", "start"),
    ("band kar do", "CLOSE_CANDIDATE", "band kar do"),
    ("band karo", "CLOSE_CANDIDATE", "band karo"),
    ("बंद कर दो", "CLOSE_CANDIDATE", "बंद कर दो"),
    ("बंद करो", "CLOSE_CANDIDATE", "बंद करो"),
    ("close", "CLOSE_CANDIDATE", "close"),
    ("search kar do", "FIND", "search kar do"),
    ("search karo", "FIND", "search karo"),
    ("सर्च करो", "FIND", "सर्च करो"),
    ("dhundo", "FIND", "dhundo"),
    ("dhundho", "FIND", "dhundo"),
    ("ढूंढो", "FIND", "ढूंढो"),
    ("khojo", "FIND", "khojo"),
    ("खोजो", "FIND", "खोजो"),
    ("search", "FIND", "search"),
    ("find", "FIND", "find"),
    ("play karo", "PLAY_OR_RUN_CANDIDATE", "play karo"),
    ("chalao", "PLAY_OR_RUN_CANDIDATE", "chalao"),
    ("चलाओ", "PLAY_OR_RUN_CANDIDATE", "चलाओ"),
    ("play", "PLAY_OR_RUN_CANDIDATE", "play"),
    ("run", "PLAY_OR_RUN_CANDIDATE", "run"),
    ("pause karo", "STOP_CANDIDATE", "pause karo"),
    ("rok do", "STOP_CANDIDATE", "rok do"),
    ("रोक दो", "STOP_CANDIDATE", "रोक दो"),
    ("roko", "STOP_CANDIDATE", "roko"),
    ("रोको", "STOP_CANDIDATE", "रोको"),
    ("pause", "STOP_CANDIDATE", "pause"),
    ("stop", "STOP_CANDIDATE", "stop"),
    ("type karo", "TYPE", "type karo"),
    ("टाइप करो", "TYPE", "टाइप करो"),
    ("likho", "TYPE", "likho"),
    ("लिखो", "TYPE", "लिखो"),
    ("type", "TYPE", "type"),
    ("write", "TYPE", "write"),
    ("bana do", "CREATE", "bana do"),
    ("बना दो", "CREATE", "बना दो"),
    ("banao", "CREATE", "banao"),
    ("बनाओ", "CREATE", "बनाओ"),
    ("create", "CREATE", "create"),
    ("make", "CREATE", "make"),
    ("badhao", "INCREASE", "badhao"),
    ("बढ़ाओ", "INCREASE", "बढ़ाओ"),
    ("increase", "INCREASE", "increase"),
    ("ghatao", "DECREASE", "ghatao"),
    ("घटाओ", "DECREASE", "घटाओ"),
    ("decrease", "DECREASE", "decrease"),
    ("kam kar do", "DECREASE_CANDIDATE", "kam kar do"),
    ("kam karo", "DECREASE_CANDIDATE", "kam karo"),
    ("कम कर दो", "DECREASE_CANDIDATE", "कम कर दो"),
    ("कम करो", "DECREASE_CANDIDATE", "कम करो"),
    ("minimize karo", "MINIMIZE", "minimize karo"),
    ("मिनिमाइज़ करो", "MINIMIZE", "मिनिमाइज़ करो"),
    ("minimize", "MINIMIZE", "minimize"),
    ("maximize karo", "MAXIMIZE", "maximize karo"),
    ("मैक्सिमाइज़ करो", "MAXIMIZE", "मैक्सिमाइज़ करो"),
    ("maximize", "MAXIMIZE", "maximize"),
    ("batao", "REPORT", "batao"),
    ("बताओ", "REPORT", "बताओ"),
    ("dikhao", "SHOW", "dikhao"),
    ("दिखाओ", "SHOW", "दिखाओ"),
    ("show", "SHOW", "show"),
    ("list", "SHOW", "list"),
    ("phir se", "REPEAT", "phir se"),
    ("फिर से", "REPEAT", "फिर से"),
    ("repeat", "REPEAT", "repeat"),
    ("cancel karo", "CANCEL", "cancel karo"),
    ("रद्द करो", "CANCEL", "रद्द करो"),
    ("cancel", "CANCEL", "cancel"),
    ("set kar do", "SET_VALUE", "set kar do"),
    ("set karo", "SET_VALUE", "set karo"),
    ("kar do", "SET_VALUE", "kar do"),
    ("कर दो", "SET_VALUE", "कर दो"),
    ("set", "SET_VALUE", "set"),
)

_COMPILED_INTENTS: tuple[tuple[re.Pattern[str], str, str], ...] = tuple(
    (re.compile(rf"(?<!\w){re.escape(phrase)}(?!\w)", re.IGNORECASE), tok, phrase)
    for phrase, tok, _ in INTENT_LEXICON
)


def detect_intent_tokens(
    text: str,
    *,
    protected_ranges: tuple[tuple[int, int], ...] = (),
) -> tuple[tuple[str, str, int, int], ...]:
    """Detect anchored intent tokens ONLY outside protected literal ranges."""
    found: list[tuple[str, str, int, int]] = []
    occupied: list[tuple[int, int]] = list(protected_ranges)

    for pat, intent_tok, phrase in _COMPILED_INTENTS:
        for m in pat.finditer(text):
            if any(not (m.end() <= s or m.start() >= e) for s, e in occupied):
                continue
            occupied.append((m.start(), m.end()))
            found.append((intent_tok, text[m.start() : m.end()], m.start(), m.end()))

    found.sort(key=lambda item: item[2])
    return tuple(found)


def annotate_tokens_with_intents(
    tokens: tuple[NormalizationToken, ...],
    detected: tuple[tuple[str, str, int, int], ...],
) -> tuple[NormalizationToken, ...]:
    """Annotate tokens whose spans overlap detected intent phrases."""
    annotated: list[NormalizationToken] = []
    for tok in tokens:
        itok: str | None = None
        for cand_intent, _raw, s, e in detected:
            if tok.start_offset >= s and tok.end_offset <= e:
                itok = cand_intent
                break
        if itok is not None:
            annotated.append(
                NormalizationToken(
                    raw_value=tok.raw_value,
                    normalized_value=tok.normalized_value,
                    start_offset=tok.start_offset,
                    end_offset=tok.end_offset,
                    script=tok.script,
                    token_kind="COMMAND_WORD",
                    intent_token=itok,
                )
            )
        else:
            annotated.append(tok)
    return tuple(annotated)
