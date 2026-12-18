"""Reviewed currency, measurement unit, & date/time speech expansion (no silent conversions)."""

from __future__ import annotations

import re

from jarvis_lite.voice.text_normalization.english_numbers import (
    int_to_english_words,
    numeric_string_to_english,
    ordinal_to_english_words,
    year_to_english_words,
)
from jarvis_lite.voice.text_normalization.hindi_numbers import (
    int_to_hindi_words,
    numeric_string_to_hindi,
)
from jarvis_lite.voice.text_normalization.models import ResponseStatusMetadata, TransformationEdit
from jarvis_lite.voice.text_normalization.unicode_policy import normalize_devanagari_digits

_UNIT_TABLE: dict[str, tuple[str, str, str]] = {
    # token_key -> (english_singular, english_plural, hindi)
    "KB": ("kilobyte", "kilobytes", "किलोबाइट"),
    "MB": ("megabyte", "megabytes", "मेगाबाइट"),
    "GB": ("gigabyte", "gigabytes", "गीगाबाइट"),
    "TB": ("terabyte", "terabytes", "टेराबाइट"),
    "KiB": ("kibibyte", "kibibytes", "किबीबाइट"),
    "MiB": ("mebibyte", "mebibytes", "मेबीबाइट"),
    "GiB": ("gibibyte", "gibibytes", "गिबीबाइट"),
    "Kbps": ("kilobit per second", "kilobits per second", "किलोबिट प्रति सेकंड"),
    "Mbps": ("megabit per second", "megabits per second", "मेगाबिट प्रति सेकंड"),
    "Gbps": ("gigabit per second", "gigabits per second", "गीगाबिट प्रति सेकंड"),
    "Hz": ("hertz", "hertz", "हर्ट्ज़"),
    "MHz": ("megahertz", "megahertz", "मेगाहर्ट्ज़"),
    "GHz": ("gigahertz", "gigahertz", "गीगाहर्ट्ज़"),
    "ms": ("millisecond", "milliseconds", "मिलीसेकंड"),
    "seconds": ("second", "seconds", "सेकंड"),
    "second": ("second", "seconds", "सेकंड"),
    "°C": ("degree Celsius", "degrees Celsius", "डिग्री सेल्सियस"),
    "°F": ("degree Fahrenheit", "degrees Fahrenheit", "डिग्री फ़ारेनहाइट"),
    "%": ("percent", "percent", "प्रतिशत"),
}
# Exact case-sensitive unit alternates ordered longest-first (Mb vs MB carefully kept distinct!)
_EXACT_UNIT_MAP = {**_UNIT_TABLE, "Mb": ("megabit", "megabits", "मेगाबिट"), "Gb": ("gigabit", "gigabits", "गीगाबिट")}

_MONTHS_EN: dict[str, int] = {
    "january": 1, "february": 2, "march": 3, "april": 4, "may": 5, "june": 6,
    "july": 7, "august": 8, "september": 9, "october": 10, "november": 11, "december": 12,
}
_MONTH_NAMES_EN = {v: k.capitalize() for k, v in _MONTHS_EN.items()}
_MONTH_NAMES_HI = {
    1: "जनवरी", 2: "फ़रवरी", 3: "मार्च", 4: "अप्रैल", 5: "मई", 6: "जून",
    7: "जुलाई", 8: "अगस्त", 9: "सितंबर", 10: "अक्टूबर", 11: "नवंबर", 12: "दिसंबर",
}
_MONTHS_HI_REV = {v: k for k, v in _MONTH_NAMES_HI.items()}

_INR_RE = re.compile(r"(?:₹|Rs\.?\s*)([0-9०-९]+(?:,[0-9०-९]{2,3})*(?:\.[0-9०-९]+)?)", re.IGNORECASE)
_USD_RE = re.compile(r"\$([0-9०-९]+(?:,[0-9०-९]{3})*(?:\.[0-9०-९]+)?)")
_TIME_RE = re.compile(r"\b([01]?\d|2[0-3]):([0-5]\d)\s*(AM|PM|am|pm)\b")
_DATE_DMY_WORD_RE = re.compile(
    r"\b([0-3]?[0-9]|[०-९]{1,2})\s+("
    + "|".join(list(_MONTHS_EN.keys()) + list(_MONTHS_HI_REV.keys()))
    + r"),?\s+([12][0-9]{3}|[१२][०-९]{3})\b",
    re.IGNORECASE,
)
_SLASH_DATE_RE = re.compile(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b")

_UNIT_REGEX = re.compile(
    r"(?<![A-Za-z0-9_])([+-]?(?:[0-9०-९]+(?:,[0-9०-९]{2,3})*)(?:\.[0-9०-९]+)?)\s*("
    + "|".join(re.escape(u) for u in sorted(_EXACT_UNIT_MAP.keys(), key=len, reverse=True))
    + r")(?![A-Za-z0-9_])"
)


def _speak_currency_en(symbol: str, amount_str: str, *, english_style: str, numeric_style: str) -> str:
    clean = normalize_devanagari_digits(amount_str).replace(",", "")
    unit_sing, unit_plur, sub_sing, sub_plur = (
        ("rupee", "rupees", "paisa", "paise") if symbol == "INR" else ("dollar", "dollars", "cent", "cents")
    )
    if "." in clean:
        whole_s, frac_s = clean.split(".", 1)
        if len(frac_s) == 2 and whole_s.isdigit() and frac_s.isdigit():
            w_val = int(whole_s)
            f_val = int(frac_s)
            w_words = f"{int_to_english_words(w_val, english_style=english_style, numeric_style=numeric_style)} {unit_sing if w_val == 1 else unit_plur}"
            if f_val == 0:
                return w_words
            return f"{w_words} and {int_to_english_words(f_val, english_style=english_style)} {sub_sing if f_val == 1 else sub_plur}"
        return f"{numeric_string_to_english(clean, english_style=english_style, numeric_style=numeric_style)} {unit_plur}"
    val = int(clean)
    return f"{int_to_english_words(val, english_style=english_style, numeric_style=numeric_style)} {unit_sing if val == 1 else unit_plur}"


def _speak_currency_hi(symbol: str, amount_str: str, *, numeric_style: str) -> str:
    clean = normalize_devanagari_digits(amount_str).replace(",", "")
    unit_main, sub_unit = ("रुपये", "पैसे") if symbol == "INR" else ("डॉलर", "सेंट")
    if "." in clean:
        whole_s, frac_s = clean.split(".", 1)
        if len(frac_s) == 2 and whole_s.isdigit() and frac_s.isdigit():
            w_val = int(whole_s)
            f_val = int(frac_s)
            w_words = f"{int_to_hindi_words(w_val, style=numeric_style)} {unit_main}"
            if f_val == 0:
                return w_words
            return f"{w_words} और {int_to_hindi_words(f_val, style=numeric_style)} {sub_unit}"
        return f"{numeric_string_to_hindi(clean, numeric_style=numeric_style)} {unit_main}"
    return f"{int_to_hindi_words(int(clean), style=numeric_style)} {unit_main}"


def expand_currencies(
    text: str,
    *,
    lang_mode: str,
    english_style: str = "british",
    numeric_style: str = "indian",
) -> tuple[str, list[TransformationEdit]]:
    edits: list[TransformationEdit] = []
    out = text
    is_hi = lang_mode == "hi"

    def _sub_cur(symbol: str, pat: re.Pattern[str], source: str) -> str:
        def _repl(m: re.Match[str]) -> str:
            amt = m.group(1)
            rep = (
                _speak_currency_hi(symbol, amt, numeric_style=numeric_style)
                if is_hi
                else _speak_currency_en(symbol, amt, english_style=english_style, numeric_style=numeric_style)
            )
            edits.append(
                TransformationEdit(
                    rule_id=f"currency.{symbol.lower()}",
                    stage="currency",
                    source_span=m.span(),
                    source_text=m.group(0),
                    replacement_text=rep,
                )
            )
            return rep

        return pat.sub(_repl, source)

    out = _sub_cur("INR", _INR_RE, out)
    out = _sub_cur("USD", _USD_RE, out)
    return out, edits


def expand_dates_and_times(
    text: str,
    *,
    lang_mode: str,
    metadata: ResponseStatusMetadata | None = None,
    english_style: str = "british",
) -> tuple[str, list[TransformationEdit]]:
    edits: list[TransformationEdit] = []
    out = text
    is_hi = lang_mode == "hi"

    def _repl_time(m: re.Match[str]) -> str:
        hh = int(m.group(1))
        mm = int(m.group(2))
        mer = m.group(3).upper()
        mer_spoken = (" ".join(mer)) if not is_hi else ("ए एम" if mer == "AM" else "पी एम")
        if is_hi:
            h_w = int_to_hindi_words(hh)
            rep = f"{h_w} बजकर {int_to_hindi_words(mm)} मिनट {mer_spoken}" if mm else f"{h_w} बजे {mer_spoken}"
        else:
            h_w = int_to_english_words(hh, english_style=english_style)
            if mm == 0:
                rep = f"{h_w} {mer_spoken}"
            elif mm < 10:
                rep = f"{h_w} oh {int_to_english_words(mm, english_style=english_style)} {mer_spoken}"
            else:
                rep = f"{h_w} {int_to_english_words(mm, english_style=english_style)} {mer_spoken}"
        edits.append(
            TransformationEdit(
                rule_id="datetime.time_12h",
                stage="datetime",
                source_span=m.span(),
                source_text=m.group(0),
                replacement_text=rep,
            )
        )
        return rep

    out = _TIME_RE.sub(_repl_time, out)

    def _repl_word_date(m: re.Match[str]) -> str:
        day = int(normalize_devanagari_digits(m.group(1)))
        mon_raw = m.group(2).strip()
        year = int(normalize_devanagari_digits(m.group(3)))
        mon_num = _MONTHS_EN.get(mon_raw.lower()) or _MONTHS_HI_REV.get(mon_raw)
        if not mon_num or not (1 <= day <= 31):
            return m.group(0)
        if is_hi:
            rep = f"{int_to_hindi_words(day)} {_MONTH_NAMES_HI[mon_num]} {int_to_hindi_words(year, style='indian')}"
        else:
            rep = f"{ordinal_to_english_words(day, english_style=english_style)} of {_MONTH_NAMES_EN[mon_num]}, {year_to_english_words(year)}"
        edits.append(
            TransformationEdit(
                rule_id="datetime.word_date",
                stage="datetime",
                source_span=m.span(),
                source_text=m.group(0),
                replacement_text=rep,
            )
        )
        return rep

    out = _DATE_DMY_WORD_RE.sub(_repl_word_date, out)

    hint = metadata.date_format_hint.lower() if metadata else ""
    if hint in {"dmy", "mdy"}:

        def _repl_slash(m: re.Match[str]) -> str:
            a, b, yr = int(m.group(1)), int(m.group(2)), int(m.group(3))
            day, mon = (a, b) if hint == "dmy" else (b, a)
            if not (1 <= mon <= 12 and 1 <= day <= 31):
                return m.group(0)
            if is_hi:
                rep = f"{int_to_hindi_words(day)} {_MONTH_NAMES_HI[mon]} {int_to_hindi_words(yr, style='indian')}"
            else:
                rep = f"{ordinal_to_english_words(day, english_style=english_style)} of {_MONTH_NAMES_EN[mon]}, {year_to_english_words(yr)}"
            edits.append(
                TransformationEdit(
                    rule_id=f"datetime.slash_{hint}",
                    stage="datetime",
                    source_span=m.span(),
                    source_text=m.group(0),
                    replacement_text=rep,
                )
            )
            return rep

        out = _SLASH_DATE_RE.sub(_repl_slash, out)

    return out, edits


def expand_units(
    text: str,
    *,
    lang_mode: str,
    english_style: str = "british",
    numeric_style: str = "indian",
) -> tuple[str, list[TransformationEdit]]:
    edits: list[TransformationEdit] = []
    is_hi = lang_mode == "hi"

    def _repl(m: re.Match[str]) -> str:
        raw_num = m.group(1)
        unit = m.group(2)
        if unit not in _EXACT_UNIT_MAP:
            return m.group(0)
        sing_en, plur_en, hi_unit = _EXACT_UNIT_MAP[unit]
        clean_num = normalize_devanagari_digits(raw_num).replace(",", "")
        if is_hi:
            num_words = numeric_string_to_hindi(raw_num, numeric_style=numeric_style, is_percentage=False)
            rep = f"{num_words} {hi_unit}"
        else:
            num_words = numeric_string_to_english(
                raw_num,
                english_style=english_style,
                numeric_style=numeric_style,
                is_percentage=False,
            )
            is_one = clean_num in {"1", "1.0"}
            u_word = sing_en if is_one else plur_en
            rep = f"{num_words} {u_word}"
        edits.append(
            TransformationEdit(
                rule_id=f"unit.{unit}",
                stage="unit",
                source_span=m.span(),
                source_text=m.group(0),
                replacement_text=rep,
            )
        )
        return rep

    return _UNIT_REGEX.sub(_repl, text), edits
