"""Reviewed Unicode/word numeric, percentage, and ordinal parsing with strict validation."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass

_DEVANAGARI_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")

SUPPORTED_NUMBER_WORDS: dict[str, int] = {
    # English
    "zero": 0,
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
    "eleven": 11,
    "twelve": 12,
    "thirteen": 13,
    "fourteen": 14,
    "fifteen": 15,
    "sixteen": 16,
    "seventeen": 17,
    "eighteen": 18,
    "nineteen": 19,
    "twenty": 20,
    "thirty": 30,
    "forty": 40,
    "fifty": 50,
    "sixty": 60,
    "seventy": 70,
    "eighty": 80,
    "ninety": 90,
    "hundred": 100,
    # Hinglish
    "shunya": 0,
    "ek": 1,
    "do": 2,
    "teen": 3,
    "char": 4,
    "chaar": 4,
    "paanch": 5,
    "panch": 5,
    "chhe": 6,
    "chhah": 6,
    "saat": 7,
    "aath": 8,
    "nau": 9,
    "das": 10,
    "gyarah": 11,
    "barah": 12,
    "terah": 13,
    "chaudah": 14,
    "pandrah": 15,
    "solah": 16,
    "satrah": 17,
    "atharah": 18,
    "unnis": 19,
    "bees": 20,
    "pachees": 25,
    "tees": 30,
    "chalis": 40,
    "chaalis": 40,
    "pachas": 50,
    "pachaas": 50,
    "saath": 60,
    "sattar": 70,
    "assi": 80,
    "nabbe": 90,
    "sau": 100,
    # Hindi Devanagari
    "शून्य": 0,
    "एक": 1,
    "दो": 2,
    "तीन": 3,
    "चार": 4,
    "पांच": 5,
    "पाँच": 5,
    "छह": 6,
    "छः": 6,
    "सात": 7,
    "आठ": 8,
    "नौ": 9,
    "दस": 10,
    "ग्यारह": 11,
    "बारह": 12,
    "तेरह": 13,
    "चौदह": 14,
    "पंद्रह": 15,
    "सोलह": 16,
    "सत्रह": 17,
    "अठारह": 18,
    "उन्नीस": 19,
    "बीस": 20,
    "पच्चीस": 25,
    "तीस": 30,
    "चालीस": 40,
    "पचास": 50,
    "साठ": 60,
    "सत्तर": 70,
    "अस्सी": 80,
    "नब्बे": 90,
    "सौ": 100,
}

SUPPORTED_ORDINALS: dict[str, int] = {
    "first": 1,
    "1st": 1,
    "pehla": 1,
    "pehli": 1,
    "पहला": 1,
    "पहली": 1,
    "१st": 1,
    "second": 2,
    "2nd": 2,
    "dusra": 2,
    "dusri": 2,
    "doosra": 2,
    "doosri": 2,
    "दूसरा": 2,
    "दूसरी": 2,
    "third": 3,
    "3rd": 3,
    "teesra": 3,
    "teesri": 3,
    "तीसरा": 3,
    "तीसरी": 3,
    "fourth": 4,
    "4th": 4,
    "chautha": 4,
    "chauthi": 4,
    "चौथा": 4,
    "चौथी": 4,
    "fifth": 5,
    "5th": 5,
    "panchva": 5,
    "panchvi": 5,
    "पांचवा": 5,
    "पांचवी": 5,
}

_UNIT_WORDS = {
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
}
_TEN_WORDS = {
    "twenty": 20,
    "thirty": 30,
    "forty": 40,
    "fifty": 50,
    "sixty": 60,
    "seventy": 70,
    "eighty": 80,
    "ninety": 90,
}

_PCT_SUFFIX_RE = re.compile(r"(?:\s*%|\s*percent|\s*pratishat|\s*प्रतिशत)\s*$", re.IGNORECASE)
_PURE_INT_OR_FLOAT_RE = re.compile(r"^-?\d+(?:\.\d+)?$")


@dataclass(frozen=True)
class ParsedNumber:
    valid: bool
    value: int | float | None = None
    is_percentage: bool = False
    error_code: str | None = None
    reason: str | None = None


class NumericArgumentParser:
    """Centralized parser for ASCII digits, Devanagari digits, reviewed number words, and ordinals."""

    def normalize_digits(self, text: str) -> str:
        return text.translate(_DEVANAGARI_DIGITS)

    def parse_ordinal(self, text: str) -> int | None:
        cleaned = self.normalize_digits(" ".join(text.strip().lower().split()))
        if cleaned in SUPPORTED_ORDINALS:
            return SUPPORTED_ORDINALS[cleaned]
        if cleaned.isdigit():
            val = int(cleaned)
            return val if val >= 1 else None
        return None

    def parse_number(
        self,
        raw_expr: str,
        *,
        min_value: float | None = None,
        max_value: float | None = None,
        integer_only: bool = False,
    ) -> ParsedNumber:
        if isinstance(raw_expr, bool):
            return ParsedNumber(False, error_code="INVALID_ARGUMENT", reason="Booleans are not valid numeric arguments.")

        s = " ".join(str(raw_expr).strip().split())
        if not s:
            return ParsedNumber(False, error_code="MISSING_NUMBER", reason="Numeric value missing.")

        is_pct = bool(_PCT_SUFFIX_RE.search(s))
        core = _PCT_SUFFIX_RE.sub("", s).strip()
        core_norm = self.normalize_digits(core).lower()

        if core_norm in {"true", "false"}:
            return ParsedNumber(False, is_percentage=is_pct, error_code="INVALID_ARGUMENT", reason="Booleans are not valid numbers.")
        if core_norm in {"nan", "inf", "-inf", "+inf", "infinity", "-infinity"}:
            return ParsedNumber(False, is_percentage=is_pct, error_code="INVALID_ARGUMENT", reason="Non-finite numeric values are rejected.")

        val: int | float | None = None
        if _PURE_INT_OR_FLOAT_RE.match(core_norm):
            val = float(core_norm) if "." in core_norm else int(core_norm)
        elif core_norm in SUPPORTED_NUMBER_WORDS:
            val = SUPPORTED_NUMBER_WORDS[core_norm]
        elif core_norm in {"one hundred", "ek sau", "एक सौ"}:
            val = 100
        else:
            # Handle compound English tens+unit like "twenty five" or "twenty-five"
            parts = core_norm.replace("-", " ").split()
            if len(parts) == 2 and parts[0] in _TEN_WORDS and parts[1] in _UNIT_WORDS:
                val = _TEN_WORDS[parts[0]] + _UNIT_WORDS[parts[1]]

        if val is None or not math.isfinite(float(val)):
            return ParsedNumber(
                False,
                is_percentage=is_pct,
                error_code="INVALID_ARGUMENT",
                reason=f"Unsupported or malformed numeric expression '{raw_expr}'.",
            )

        if integer_only and isinstance(val, float):
            if val.is_integer():
                val = int(val)
            else:
                return ParsedNumber(
                    False,
                    is_percentage=is_pct,
                    error_code="INVALID_ARGUMENT",
                    reason=f"Argument must be an integer, got '{raw_expr}'.",
                )

        if min_value is not None and float(val) < min_value:
            return ParsedNumber(
                False,
                value=val,
                is_percentage=is_pct,
                error_code="NUMERIC_OUT_OF_RANGE",
                reason=f"Value {val} is below allowed minimum {min_value}.",
            )
        if max_value is not None and float(val) > max_value:
            return ParsedNumber(
                False,
                value=val,
                is_percentage=is_pct,
                error_code="NUMERIC_OUT_OF_RANGE",
                reason=f"Value {val} exceeds allowed maximum {max_value}.",
            )

        return ParsedNumber(True, value=val, is_percentage=is_pct)
