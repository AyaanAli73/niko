"""Exact Decimal-based English integer, grouped, decimal, ordinal, & percentage expansion."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation

_ONES = (
    "zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine",
    "ten", "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen",
    "seventeen", "eighteen", "nineteen",
)
_TENS = ("", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety")
_ORDINAL_ONES = {
    0: "zeroth", 1: "first", 2: "second", 3: "third", 4: "fourth", 5: "fifth",
    6: "sixth", 7: "seventh", 8: "eighth", 9: "ninth", 10: "tenth",
    11: "eleventh", 12: "twelfth", 13: "thirteenth", 14: "fourteenth", 15: "fifteenth",
    16: "sixteenth", 17: "seventeenth", 18: "eighteenth", 19: "nineteenth",
}
_ORDINAL_TENS = {
    20: "twentieth", 30: "thirtieth", 40: "fortieth", 50: "fiftieth",
    60: "sixtieth", 70: "seventieth", 80: "eightieth", 90: "ninetieth",
}


def digits_to_english_words(digits: str) -> str:
    return " ".join(_ONES[int(ch)] for ch in digits if ch.isdigit())


def _below_100(n: int) -> str:
    if n < 20:
        return _ONES[n]
    tens, rem = divmod(n, 10)
    return _TENS[tens] if rem == 0 else f"{_TENS[tens]}-{_ONES[rem]}"


def _below_1000(n: int, *, use_and: bool = True) -> str:
    if n < 100:
        return _below_100(n)
    hundreds, rem = divmod(n, 100)
    prefix = f"{_ONES[hundreds]} hundred"
    if rem == 0:
        return prefix
    joiner = " and " if use_and else " "
    return f"{prefix}{joiner}{_below_100(rem)}"


def int_to_english_words(
    value: int,
    *,
    english_style: str = "british",
    numeric_style: str = "international",
) -> str:
    if value < 0:
        return f"minus {int_to_english_words(-value, english_style=english_style, numeric_style=numeric_style)}"
    if value == 0:
        return "zero"
    if value >= 10**12:
        return digits_to_english_words(str(value)[:24])

    use_and = english_style.strip().lower() != "american"
    style = numeric_style.strip().lower()

    if style == "indian" and value >= 100_000:
        parts: list[str] = []
        crores, rem = divmod(value, 10_000_000)
        if crores:
            parts.append(f"{int_to_english_words(crores, english_style=english_style, numeric_style='international')} crore")
        lakhs, rem = divmod(rem, 100_000)
        if lakhs:
            parts.append(f"{_below_100(lakhs)} lakh")
        thousands, rem = divmod(rem, 1_000)
        if thousands:
            parts.append(f"{_below_1000(thousands, use_and=use_and)} thousand")
        if rem:
            if rem < 100 and parts and use_and:
                parts.append(f"and {_below_100(rem)}")
            else:
                parts.append(_below_1000(rem, use_and=use_and))
        return " ".join(parts)

    scales = ((1_000_000_000, "billion"), (1_000_000, "million"), (1_000, "thousand"))
    parts = []
    rem = value
    for divisor, label in scales:
        chunk, rem = divmod(rem, divisor)
        if chunk:
            parts.append(f"{_below_1000(chunk, use_and=use_and)} {label}")
    if rem:
        if rem < 100 and parts and use_and:
            parts.append(f"and {_below_100(rem)}")
        else:
            parts.append(_below_1000(rem, use_and=use_and))
    return " ".join(parts)


def ordinal_to_english_words(value: int, *, english_style: str = "british") -> str:
    if value <= 0 or value >= 1_000_000:
        return int_to_english_words(value, english_style=english_style)
    if value in _ORDINAL_ONES:
        return _ORDINAL_ONES[value]
    if value < 100:
        if value in _ORDINAL_TENS:
            return _ORDINAL_TENS[value]
        tens, rem = divmod(value, 10)
        return f"{_TENS[tens]}-{_ORDINAL_ONES[rem]}"
    prefix = int_to_english_words((value // 100) * 100, english_style=english_style)
    rem = value % 100
    if rem == 0:
        return f"{prefix}th"
    joiner = " and " if english_style.strip().lower() != "american" else " "
    return f"{prefix}{joiner}{ordinal_to_english_words(rem, english_style=english_style)}"


def numeric_string_to_english(
    raw_number: str,
    *,
    english_style: str = "british",
    numeric_style: str = "international",
    is_percentage: bool = False,
) -> str:
    """Exact Decimal/lexical expansion without floating-point digit loss."""
    clean = raw_number.strip().replace(",", "")
    neg = clean.startswith("-")
    if neg or clean.startswith("+"):
        clean = clean[1:]

    # Significant leading zero code (e.g. "007", not "0.05")
    if "." not in clean and len(clean) > 1 and clean.startswith("0") and clean.isdigit():
        spoken = digits_to_english_words(clean)
        return f"minus {spoken}" if neg else spoken

    try:
        Decimal(clean)
    except InvalidOperation:
        return raw_number

    if "." in clean:
        int_s, frac_s = clean.split(".", 1)
        int_val = int(int_s) if int_s else 0
        int_words = int_to_english_words(int_val, english_style=english_style, numeric_style=numeric_style)
        frac_words = digits_to_english_words(frac_s[:16])
        spoken = f"{int_words} point {frac_words}" if frac_words else int_words
    else:
        int_val = int(clean)
        spoken = int_to_english_words(int_val, english_style=english_style, numeric_style=numeric_style)

    if neg and spoken != "zero":
        spoken = f"minus {spoken}"
    if is_percentage:
        spoken = f"{spoken} percent"
    return spoken


def year_to_english_words(year: int) -> str:
    """Natural spoken year phrasing (e.g., 2026 -> 'twenty twenty-six', 2005 -> 'two thousand five')."""
    if not (1000 <= year <= 2999):
        return int_to_english_words(year)
    if 2000 <= year <= 2009:
        return "two thousand" if year == 2000 else f"two thousand {_ONES[year - 2000]}"
    hi, lo = divmod(year, 100)
    if lo == 0:
        return f"{_below_100(hi)} hundred"
    if lo < 10:
        return f"{_below_100(hi)} oh {_ONES[lo]}"
    return f"{_below_100(hi)} {_below_100(lo)}"
