"""Reviewed irregular Hindi (0-100), Devanagari digit, and English numeric parsing."""

from __future__ import annotations

import re
from dataclasses import dataclass

from jarvis_lite.brain.number_parser import NumericArgumentParser
from jarvis_lite.voice.normalization.unicode_policy import normalize_devanagari_digits

# Reviewed full irregular Hindi 0..100 vocabulary (Roman Hindi + Devanagari).
# Intentionally explicit instead of naive tens+units concatenation so irregular Hindi forms
# like pachees/25, unnis/19, ikhattar/71, pachhattar/75, ninyanve/99 map deterministically.
EXTENDED_HINDI_NUMBER_WORDS: dict[str, int] = {
    "shunya": 0, "zero": 0, "शून्य": 0,
    "ek": 1, "एक": 1,
    "do": 2, "दो": 2,
    "teen": 3, "तीन": 3,
    "char": 4, "chaar": 4, "चार": 4,
    "paanch": 5, "panch": 5, "पांच": 5, "पाँच": 5,
    "chhe": 6, "chhah": 6, "छह": 6, "छः": 6,
    "saat": 7, "सात": 7,
    "aath": 8, "आठ": 8,
    "nau": 9, "नौ": 9,
    "das": 10, "दस": 10,
    "gyarah": 11, "ग्यारह": 11,
    "barah": 12, "बारह": 12,
    "terah": 13, "तेरह": 13,
    "chaudah": 14, "चौदह": 14,
    "pandrah": 15, "पंद्रह": 15,
    "solah": 16, "सोलह": 16,
    "satrah": 17, "सत्रह": 17,
    "atharah": 18, "अठारह": 18,
    "unnis": 19, "उन्नीस": 19,
    "bees": 20, "बीस": 20,
    "ikkees": 21, "ikkis": 21, "इक्कीस": 21,
    "baees": 22, "bais": 22, "बाईस": 22,
    "tees": 30, "तीस": 30,
    "teees": 23, "teis": 23, "तेईस": 23,
    "chaubees": 24, "chaubis": 24, "चौबीस": 24,
    "pachees": 25, "pachis": 25, "पच्चीस": 25,
    "chhabbees": 26, "chhabbis": 26, "छब्बीस": 26,
    "sattaees": 27, "sattais": 27, "सत्ताईस": 27,
    "atthaees": 28, "atthais": 28, "अट्ठाईस": 28,
    "untees": 29, "untis": 29, "उनतीस": 29,
    "ikattees": 31, "iktis": 31, "इकतीस": 31,
    "battees": 32, "battis": 32, "बत्तीस": 32,
    "taintees": 33, "taintis": 33, "तैंतीस": 33,
    "chautees": 34, "chautis": 34, "चौंतीस": 34,
    "paintees": 35, "paintis": 35, "पैंतीस": 35,
    "chhattees": 36, "chhattis": 36, "छत्तीस": 36,
    "saintees": 37, "saintis": 37, "सैंतीस": 37,
    "adtees": 38, "adtis": 38, "अड़तीस": 38,
    "untalees": 39, "untalis": 39, "उनतालीस": 39,
    "chalis": 40, "chaalis": 40, "चालीस": 40,
    "iktalees": 41, "iktalis": 41, "इकतालीस": 41,
    "bayalees": 42, "bayalis": 42, "बयालीस": 42,
    "taintalees": 43, "taintalis": 43, "तैंतालीस": 43,
    "chawalees": 44, "chawalis": 44, "चवालीस": 44,
    "paintalees": 45, "paintalis": 45, "पैंतालीस": 45,
    "chhiyalees": 46, "chhiyalis": 46, "छियालीस": 46,
    "saintalees": 47, "saintalis": 47, "सैंतालीस": 47,
    "adtalees": 48, "adtalis": 48, "अड़तालीस": 48,
    "unchaas": 49, "unchas": 49, "उनचास": 49,
    "pachas": 50, "pachaas": 50, "पचास": 50,
    "ikyaavan": 51, "ikyavan": 51, "इक्यावन": 51,
    "baavan": 52, "bavan": 52, "बावन": 52,
    "tirpan": 53, "तिरेपन": 53, "तिरपन": 53,
    "chauvan": 54, "चउवन": 54, "चौवन": 54,
    "pachpan": 55, "पचपन": 55,
    "chhappan": 56, "छप्पन": 56,
    "sattavan": 57, "सत्तावन": 57,
    "atthavan": 58, "अट्ठावन": 58,
    "unsath": 59, "उनसठ": 59,
    "saath": 60, "साठ": 60,
    "iksath": 61, "इकसठ": 61,
    "baasath": 62, "basath": 62, "बासठ": 62,
    "tirsath": 63, "तिरेसठ": 63, "तिरसठ": 63,
    "chausath": 64, "चौंसठ": 64,
    "painsath": 65, "पैंसठ": 65,
    "chhiyasath": 66, "छियासठ": 66,
    "sadsath": 67, "सड़सठ": 67,
    "adsath": 68, "अड़सठ": 68,
    "unhattar": 69, "उनहत्तर": 69,
    "sattar": 70, "सत्तर": 70,
    "ikhattar": 71, "इकहत्तर": 71,
    "bahattar": 72, "बहत्तर": 72,
    "tihattar": 73, "तिहत्तर": 73,
    "chauhattar": 74, "चौहत्तर": 74,
    "pachhattar": 75, "pachhatar": 75, "पचहत्तर": 75,
    "chhihattar": 76, "छिहत्तर": 76,
    "satattar": 77, "सतहत्तर": 77,
    "athattar": 78, "अठहत्तर": 78,
    "unyaasi": 79, "unasi": 79, "उनासी": 79,
    "assi": 80, "अस्सी": 80,
    "ikyaasi": 81, "ikyasi": 81, "इक्यासी": 81,
    "bayaasi": 82, "bayasi": 82, "बयासी": 82,
    "tiraasi": 83, "tirasi": 83, "तिरासी": 83,
    "chauraasi": 84, "chaurasi": 84, "चौरासी": 84,
    "pachaasi": 85, "pachasi": 85, "पचासी": 85,
    "chhiyaasi": 86, "chhiyasi": 86, "छियासी": 86,
    "sataasi": 87, "satasi": 87, "सत्तासी": 87,
    "atthaasi": 88, "athasi": 88, "अट्ठासी": 88,
    "navaasi": 89, "navasi": 89, "नवासी": 89,
    "nabbe": 90, "नब्बे": 90,
    "ikyaanve": 91, "ikyanve": 91, "इक्यानवे": 91,
    "baanve": 92, "banve": 92, "बानवे": 92,
    "tiraanve": 93, "tiranve": 93, "तिरानवे": 93,
    "chauraanve": 94, "chauranve": 94, "चौरानवे": 94,
    "pachaanve": 95, "pachanve": 95, "पचानवे": 95, "पंचाने": 95,
    "chhiyaanve": 96, "chhiyanve": 96, "छियानवे": 96,
    "sataanve": 97, "satanve": 97, "सत्तानवे": 97,
    "atthaanve": 98, "atthanve": 98, "अट्ठानवे": 98,
    "ninyaanve": 99, "ninyanve": 99, "निन्यानवे": 99,
    "sau": 100, "ek sau": 100, "सौ": 100, "एक सौ": 100,
}

_PCT_RE = re.compile(r"(?:\s*%|\s*percent|\s*pratishat|\s*प्रतिशत)\s*$", re.IGNORECASE)
_VERB_BEFORE_DO_RE = re.compile(
    r"(?:khol|kar|bana|bata|likh|rok|chala|rehne|chhod|chhor|bhej|de|le|khul|band\s+kar|"
    r"खोल|कर|बना|बता|लिख|रोक|चला|रहने|छोड़|भेज|दे|ले|बंद\s*कर)\s+$",
    re.IGNORECASE,
)
_RELATIVE_CUE_RE = re.compile(
    r"(?:\b(?:aur\s+(?:badhao|ghatao|kam\s+karo|increase|decrease)|"
    r"(?:badhao|ghatao|increase|decrease|raise|lower)\s+(?:by)?|thoda\s+|thodi\s+)\b"
    r"|और\s*(?:बढ़ाओ|घटाओ|कम\s*करो)|थोड़ा\s*)",
    re.IGNORECASE,
)


_ENGLISH_NUMBER_WORDS: dict[str, int] = {
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
    "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16,
    "seventeen": 17, "eighteen": 18, "nineteen": 19, "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50,
    "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90, "hundred": 100, "one hundred": 100,
    "twenty five": 25, "twenty-five": 25, "thirty five": 35, "forty five": 45, "fifty five": 55,
    "sixty five": 65, "seventy five": 75, "eighty five": 85, "ninety five": 95,
}
_COMBINED_NUMBER_WORDS: dict[str, int] = {**EXTENDED_HINDI_NUMBER_WORDS, **_ENGLISH_NUMBER_WORDS}
_ALL_NUMBER_WORDS_PATTERN = re.compile(
    r"(?<!\w)("
    + "|".join(re.escape(w) for w in sorted(_COMBINED_NUMBER_WORDS.keys(), key=lambda s: (-len(s), s)))
    + r")(?:\s*(%|percent|pratishat|प्रतिशत))?(?!\w)",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class VoiceNumberMatch:
    matched: bool
    value: int | None
    raw_token: str
    start_offset: int
    end_offset: int
    is_percentage: bool = False
    is_relative: bool = False
    ambiguous: bool = False
    error_code: str | None = None
    reason: str | None = None


class VoiceNumericParser:
    """Deterministic multilingual number extractor preserving values without clamping or guessing."""

    def __init__(self, base_parser: NumericArgumentParser | None = None) -> None:
        self._base = base_parser or NumericArgumentParser()

    def parse_token_or_phrase(self, expr: str) -> int | float | None:
        cleaned = normalize_devanagari_digits(" ".join(expr.strip().lower().split()))
        cleaned_no_pct = _PCT_RE.sub("", cleaned).strip()
        if cleaned_no_pct in EXTENDED_HINDI_NUMBER_WORDS:
            return EXTENDED_HINDI_NUMBER_WORDS[cleaned_no_pct]
        parsed = self._base.parse_number(cleaned, integer_only=False)
        if parsed.valid and parsed.value is not None:
            return parsed.value
        return None

    def extract_command_number(
        self,
        text: str,
        *,
        full_sentence: str | None = None,
    ) -> VoiceNumberMatch | None:
        """Inspect numeric words/digits inside a non-literal command span cleanly."""
        src = text
        ctx = full_sentence or text
        is_rel = bool(_RELATIVE_CUE_RE.search(ctx))

        matches: list[VoiceNumberMatch] = []
        # 1. Digits (ASCII or Devanagari) with optional % / percent / pratishat
        for m in re.finditer(
            r"(?<![A-Za-z0-9_.])([+-]?[\d०-९]+(?:\.[\d०-९]+)?)(?:\s*(%|percent|pratishat|प्रतिशत))?(?![A-Za-z0-9_])",
            src,
            re.IGNORECASE,
        ):
            raw_num = m.group(1)
            norm_num = normalize_devanagari_digits(raw_num)
            pct = m.group(2) is not None
            try:
                fval = float(norm_num)
            except ValueError:
                continue
            if not fval.is_integer():
                matches.append(
                    VoiceNumberMatch(
                        matched=True,
                        value=None,
                        raw_token=m.group(0).strip(),
                        start_offset=m.start(),
                        end_offset=m.end(),
                        is_percentage=pct,
                        is_relative=is_rel,
                        ambiguous=True,
                        error_code="TRANSCRIPT_NUMBER_AMBIGUOUS",
                        reason=f"Non-integer numeric token '{raw_num}' requires confirmation.",
                    )
                )
                continue
            ival = int(norm_num)
            matches.append(
                VoiceNumberMatch(
                    matched=True,
                    value=ival,
                    raw_token=m.group(0).strip(),
                    start_offset=m.start(),
                    end_offset=m.end(),
                    is_percentage=pct,
                    is_relative=is_rel,
                    ambiguous=False,
                )
            )

        # 2. Reviewed English & Hindi/Hinglish word numbers (single pre-compiled alternation)
        occupied = [(x.start_offset, x.end_offset) for x in matches]
        for m in _ALL_NUMBER_WORDS_PATTERN.finditer(src):
            if any(not (m.end() <= s or m.start() >= e) for s, e in occupied):
                continue
            word = m.group(1).lower()
            if word in {"do", "दो"}:
                preceding = src[: m.start()]
                if _VERB_BEFORE_DO_RE.search(preceding):
                    continue
            val = _COMBINED_NUMBER_WORDS.get(word)
            if val is None:
                parsed_v = self.parse_token_or_phrase(word)
                val = int(parsed_v) if isinstance(parsed_v, int) else None
            if isinstance(val, int):
                occupied.append((m.start(), m.end()))
                matches.append(
                    VoiceNumberMatch(
                        matched=True,
                        value=val,
                        raw_token=m.group(0).strip(),
                        start_offset=m.start(),
                        end_offset=m.end(),
                        is_percentage=m.group(2) is not None,
                        is_relative=is_rel,
                        ambiguous=False,
                    )
                )

        if not matches:
            return None
        matches.sort(key=lambda x: x.start_offset)
        if len(matches) > 1:
            # Multiple distinct unquoted numbers in one command phrase -> ambiguous unless clarified
            return VoiceNumberMatch(
                matched=True,
                value=None,
                raw_token=", ".join(m.raw_token for m in matches),
                start_offset=matches[0].start_offset,
                end_offset=matches[-1].end_offset,
                is_relative=is_rel,
                ambiguous=True,
                error_code="TRANSCRIPT_NUMBER_AMBIGUOUS",
                reason="Multiple numeric values found in voice command; please clarify exact value.",
            )
        return matches[0]
