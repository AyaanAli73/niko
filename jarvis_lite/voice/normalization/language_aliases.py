"""Optional Roman Hindi display dictionary & grammar-bound assistant/polite particle extraction."""

from __future__ import annotations

import re

from jarvis_lite.voice.normalization.models import DisplayMode, LiteralSpan

# Reviewed bounded Roman Hindi display mapping (used ONLY for DisplayMode.ROMAN_HINDI / BILINGUAL).
# Unsupported words and personal names remain in their original script untouched (never machine-translated).
REVIEWED_DEVANAGARI_DISPLAY_MAP: dict[str, str] = {
    "जार्विस": "Jarvis",
    "जारविस": "Jarvis",
    "हे जार्विस": "Hey Jarvis",
    "कृपया": "kripya",
    "ज़रा": "zara",
    "क्रोम": "Chrome",
    "गूगल क्रोम": "Google Chrome",
    "गूगल": "Google",
    "यूट्यूब": "YouTube",
    "नोटपैड": "Notepad",
    "कैलकुलेटर": "Calculator",
    "वीएस कोड": "VS Code",
    "वी एस कोड": "VS Code",
    "वीएसकोड": "VS Code",
    "एज": "Edge",
    "फाइल एक्सप्लोरर": "File Explorer",
    "फ़ाइल एक्सप्लोरर": "File Explorer",
    "ब्राउज़र": "browser",
    "ब्राउजर": "browser",
    "वॉल्यूम": "Volume",
    "आवाज़": "awaaz",
    "आवाज": "awaaz",
    "खोलो": "kholo",
    "खोल दो": "khol do",
    "खोल": "khol",
    "बंद करो": "band karo",
    "बंद कर दो": "band kar do",
    "चलाओ": "chalao",
    "रोको": "roko",
    "रोक दो": "rok do",
    "सर्च करो": "search karo",
    "खोजो": "khojo",
    "ढूंढो": "dhundo",
    "लिखो": "likho",
    "बनाओ": "banao",
    "बढ़ाओ": "badhao",
    "घटाओ": "ghatao",
    "कम करो": "kam karo",
    "कम कर दो": "kam kar do",
    "मिनिमाइज़ करो": "minimize karo",
    "मैक्सिमाइज़ करो": "maximize karo",
    "दिखाओ": "dikhao",
    "बताओ": "batao",
    "कर दो": "kar do",
    "करो": "karo",
    "मत": "mat",
    "नहीं": "nahi",
    "नहीं करना": "nahi karna",
    "रहने दो": "rehne do",
    "पहला": "pehla",
    "पहली": "pehli",
    "दूसरा": "dusra",
    "दूसरी": "dusri",
    "तीसरा": "teesra",
    "तीसरी": "teesri",
    "वाली": "wali",
    "वाला": "wala",
    "फाइल": "file",
    "फ़ाइल": "file",
    "पीडीएफ": "PDF",
    "फोल्डर": "folder",
    "फ़ोल्डर": "folder",
    "डेस्कटॉप": "Desktop",
    "डॉक्यूमेंट्स": "Documents",
    "डाउनलोड्स": "Downloads",
    "प्रोजेक्ट्स": "Projects",
    "पर": "par",
    "में": "mein",
    "से": "se",
    "और": "aur",
    "चालीस": "chalis",
    "पचास": "pachas",
    "बीस": "bees",
    "पच्चीस": "pachis",
    "तीस": "tees",
    "साठ": "saath",
    "सत्तर": "sattar",
    "पचहत्तर": "pachhattar",
    "अस्सी": "assi",
    "नब्बे": "nabbe",
    "सौ": "sau",
    "प्रतिशत": "percent",
    "हाँ": "haan",
}

_ASSISTANT_BOUNDARY_RE = re.compile(
    r"^(hey\s+jarvis|hello\s+jarvis|hi\s+jarvis|jarvis|हे\s+जार्विस|जार्विस|जारविस)\s*[,:]?\s+(.+)$",
    re.IGNORECASE,
)
_POLITE_LEADING_RE = re.compile(
    r"^(?:please\s+karo|please|kindly|zara|bhai|kripya|कृपया|ज़रा)\s+(.+)$",
    re.IGNORECASE,
)
_POLITE_TRAILING_RE = re.compile(
    r"^(.+?)\s+(?:please\s+karo|please|kindly|kripya|ji|bhai|कृपया|जी|भाई)$",
    re.IGNORECASE,
)


def strip_grammar_prefixes(text: str) -> tuple[str, str | None, tuple[str, ...]]:
    """Strip assistant-name & polite prefixes ONLY at command grammar boundaries cleanly."""
    working = text.strip()
    assistant_prefix: str | None = None
    stripped_polite: list[str] = []

    m_asst = _ASSISTANT_BOUNDARY_RE.match(working)
    if m_asst and m_asst.group(2).strip():
        assistant_prefix = m_asst.group(1).strip()
        working = m_asst.group(2).strip()

    # Strip trailing sentence punctuation cleanly before suffix politeness check
    while working and working[-1] in {".", "।", "॥", "!", "?"} and not working.endswith(".."):
        working = working[:-1].rstrip()

    for _ in range(2):
        ml = _POLITE_LEADING_RE.match(working)
        if ml and ml.group(1).strip():
            tok = working[: ml.start(1)].strip()
            stripped_polite.append(tok)
            working = ml.group(1).strip()
            continue
        mr = _POLITE_TRAILING_RE.match(working)
        if mr and mr.group(1).strip():
            tok = working[mr.end(1) :].strip()
            stripped_polite.append(tok)
            working = mr.group(1).strip()
            continue
        break

    return working, assistant_prefix, tuple(stripped_polite)


def render_display_transcript(
    raw_text: str,
    *,
    display_mode: DisplayMode,
    literal_spans: tuple[LiteralSpan, ...] = (),
) -> str:
    """Render display text safely without mutating protected literal payloads or guessing names."""
    if display_mode == DisplayMode.ORIGINAL:
        return raw_text

    # Mask literal spans temporarily so display mapping never corrupts queries/names/paths
    spans_sorted = sorted(literal_spans, key=lambda s: s.start_offset)
    parts: list[str] = []
    cursor = 0
    for sp in spans_sorted:
        if sp.start_offset >= cursor and sp.end_offset <= len(raw_text):
            parts.append(_map_non_literal_roman(raw_text[cursor : sp.start_offset]))
            parts.append(raw_text[sp.start_offset : sp.end_offset])
            cursor = sp.end_offset
    parts.append(_map_non_literal_roman(raw_text[cursor:]))
    roman = " ".join("".join(parts).split())
    # Clean Devanagari danda cleanly in Roman display
    roman = roman.replace(" ।", ".").replace("।", ".")

    if display_mode == DisplayMode.ROMAN_HINDI:
        return roman
    if roman.lower() == raw_text.strip().lower():
        return raw_text
    return f"{raw_text} | [Roman Hindi: {roman}]"


def _map_non_literal_roman(segment: str) -> str:
    if not segment:
        return ""
    out = segment
    for hi_phrase in sorted(REVIEWED_DEVANAGARI_DISPLAY_MAP.keys(), key=lambda x: (-len(x), x)):
        rom = REVIEWED_DEVANAGARI_DISPLAY_MAP[hi_phrase]
        out = re.sub(rf"(?<!\w){re.escape(hi_phrase)}(?!\w)", rom, out)
    # Translate Devanagari digits for display
    return out.translate(str.maketrans("०१२३४५६७८९", "0123456789"))
