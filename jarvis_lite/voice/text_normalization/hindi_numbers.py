"""Reviewed 0-99 irregular Hindi number table, Indian grouping, Devanagari digits, & decimals."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation

from jarvis_lite.voice.text_normalization.unicode_policy import normalize_devanagari_digits

# Explicit 0..100 Devanagari lexical lookup (never tens+units concatenation).
HINDI_0_TO_100: tuple[str, ...] = (
    "शून्य", "एक", "दो", "तीन", "चार", "पाँच", "छह", "सात", "आठ", "नौ", "दस",
    "ग्यारह", "बारह", "तेरह", "चौदह", "पंद्रह", "सोलह", "सत्रह", "अठारह", "उन्नीस", "बीस",
    "इक्कीस", "बाईस", "तेईस", "चौबीस", "पच्चीस", "छब्बीस", "सत्ताईस", "अट्ठाईस", "उनतीस", "तीस",
    "इकतीस", "बत्तीस", "तैंतीस", "चौंतीस", "पैंतीस", "छत्तीस", "सैंतीस", "अड़तीस", "उनतालीस", "चालीस",
    "इकतालीस", "बयालीस", "तैंतालीस", "चवालीस", "पैंतालीस", "छियालीस", "सैंतालीस", "अड़तालीस", "उनचास", "पचास",
    "इक्यावन", "बावन", "तिरपन", "चौवन", "पचपन", "छप्पन", "सत्तावन", "अट्ठावन", "उनसठ", "साठ",
    "इकसठ", "बासठ", "तिरसठ", "चौंसठ", "पैंसठ", "छियासठ", "सड़सठ", "अड़सठ", "उनहत्तर", "सत्तर",
    "इकहत्तर", "बहत्तर", "तिहत्तर", "चौहत्तर", "पचहत्तर", "छिहत्तर", "सतहत्तर", "अठहत्तर", "उनासी", "अस्सी",
    "इक्यासी", "बयासी", "तिरासी", "चौरासी", "पचासी", "छियासी", "सत्तासी", "अट्ठासी", "नवासी", "नब्बे",
    "इक्यानवे", "बानवे", "तिरानवे", "चौरानवे", "पचानवे", "छियानवे", "सत्तानवे", "अट्ठानवे", "निन्यानवे", "सौ",
)

_HINDI_ORDINALS: dict[int, str] = {
    1: "पहला", 2: "दूसरा", 3: "तीसरा", 4: "चौथा", 5: "पाँचवाँ",
    6: "छठा", 7: "सातवाँ", 8: "आठवाँ", 9: "नौवाँ", 10: "दसवाँ",
}


def digits_to_hindi_words(digits: str) -> str:
    clean = normalize_devanagari_digits(digits)
    return " ".join(HINDI_0_TO_100[int(ch)] for ch in clean if ch.isdigit())


def int_to_hindi_words(value: int, *, style: str = "indian") -> str:
    if value < 0:
        return f"माइनस {int_to_hindi_words(-value, style=style)}"
    if value <= 100:
        return HINDI_0_TO_100[value]
    if value >= 10**11:
        return digits_to_hindi_words(str(value)[:24])

    parts: list[str] = []
    rem = value
    if style.strip().lower() == "international" and rem >= 1_000_000:
        billions, rem = divmod(rem, 1_000_000_000)
        if billions:
            parts.append(f"{int_to_hindi_words(billions, style=style)} बिलियन")
        millions, rem = divmod(rem, 1_000_000)
        if millions:
            parts.append(f"{int_to_hindi_words(millions, style=style)} मिलियन")
    else:
        arab, rem = divmod(rem, 1_000_000_000)
        if arab:
            parts.append(f"{int_to_hindi_words(arab, style='indian')} अरब")
        crore, rem = divmod(rem, 10_000_000)
        if crore:
            parts.append(f"{int_to_hindi_words(crore, style='indian')} करोड़")
        lakh, rem = divmod(rem, 100_000)
        if lakh:
            parts.append(f"{HINDI_0_TO_100[lakh]} लाख")

    thousand, rem = divmod(rem, 1_000)
    if thousand:
        t_word = HINDI_0_TO_100[thousand] if thousand <= 100 else int_to_hindi_words(thousand, style=style)
        parts.append(f"{t_word} हज़ार")
    hundred, rem = divmod(rem, 100)
    if hundred:
        parts.append(f"{HINDI_0_TO_100[hundred]} सौ")
    if rem:
        parts.append(HINDI_0_TO_100[rem])
    return " ".join(parts)


def ordinal_to_hindi_words(value: int) -> str:
    if value in _HINDI_ORDINALS:
        return _HINDI_ORDINALS[value]
    return f"{int_to_hindi_words(value)}वाँ" if value > 0 else int_to_hindi_words(value)


def numeric_string_to_hindi(
    raw_number: str,
    *,
    numeric_style: str = "indian",
    is_percentage: bool = False,
) -> str:
    """Exact Decimal/lexical Hindi expansion preserving Devanagari digits and decimal zeros."""
    clean = normalize_devanagari_digits(raw_number.strip()).replace(",", "")
    neg = clean.startswith("-")
    if neg or clean.startswith("+"):
        clean = clean[1:]

    if "." not in clean and len(clean) > 1 and clean.startswith("0") and clean.isdigit():
        spoken = digits_to_hindi_words(clean)
        return f"माइनस {spoken}" if neg else spoken

    try:
        Decimal(clean)
    except InvalidOperation:
        return raw_number

    if "." in clean:
        int_s, frac_s = clean.split(".", 1)
        int_val = int(int_s) if int_s else 0
        int_words = int_to_hindi_words(int_val, style=numeric_style)
        frac_words = digits_to_hindi_words(frac_s[:16])
        spoken = f"{int_words} दशमलव {frac_words}" if frac_words else int_words
    else:
        int_val = int(clean)
        spoken = int_to_hindi_words(int_val, style=numeric_style)

    if neg and spoken != HINDI_0_TO_100[0]:
        spoken = f"माइनस {spoken}"
    if is_percentage:
        spoken = f"{spoken} प्रतिशत"
    return spoken
