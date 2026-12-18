"""Unicode-aware EN/HI/Hinglish sentence & clause chunker protecting spans & abbreviations."""

from __future__ import annotations

import re

from jarvis_lite.voice.text_normalization.unicode_policy import classify_and_scan_protected_spans

_ABBREV_PREFIXES = (
    "dr.", "mr.", "mrs.", "ms.", "prof.", "sr.", "jr.", "st.", "vs.", "e.g.", "i.e.", "etc.", "no.", "fig."
)
_SENTENCE_END_RE = re.compile(r"([.!?।॥]+)(?=\s|$)|\n+")
_CLAUSE_BREAK_RE = re.compile(r"(?<=[,;:])\s+|\s+(?=(?:lekin|लेकिन|and|aur|और|but|or|या)\s+)", re.IGNORECASE)


def _inside_protected_or_decimal(text: str, dot_pos: int, protected_ranges: list[tuple[int, int]]) -> bool:
    if any(s <= dot_pos < e for s, e in protected_ranges):
        return True
    # Decimal number like 1.5 or 2.75
    if dot_pos > 0 and dot_pos + 1 < len(text) and text[dot_pos - 1].isdigit() and text[dot_pos + 1].isdigit():
        return True
    # Honorific / abbreviation before whitespace
    prefix = text[max(0, dot_pos - 6) : dot_pos + 1].lower()
    if any(prefix.endswith(ab) for ab in _ABBREV_PREFIXES):
        return True
    return False


def chunk_text_for_speech(
    text: str,
    *,
    preferred_chunk_chars: int = 160,
    max_chunk_chars: int = 300,
    max_chunks: int = 8,
) -> tuple[list[tuple[int, int, str]], list[str]]:
    """Split text into ordered semantic sentence/clause chunks without breaking protected spans."""
    clean = (text or "").strip()
    if not clean:
        return [], []

    _, spans = classify_and_scan_protected_spans(clean, preserve_sensitive_values=True, allow_read_verbatim=True)
    prot_ranges = [(sp.start, sp.end) for sp in spans]

    # 1. Identify safe sentence boundaries
    sentences: list[tuple[int, int, str]] = []
    start = 0
    for m in _SENTENCE_END_RE.finditer(clean):
        s_idx, e_idx = m.span()
        punct = m.group(1) or ""
        if punct == "." and _inside_protected_or_decimal(clean, s_idx, prot_ranges):
            continue
        seg = clean[start:e_idx].strip()
        if seg:
            sentences.append((start, e_idx, seg))
        start = e_idx
        while start < len(clean) and clean[start].isspace():
            start += 1
    if start < len(clean):
        tail = clean[start:].strip()
        if tail:
            sentences.append((start, len(clean), tail))
    if not sentences:
        sentences = [(0, len(clean), clean)]

    # 2. Split overly long sentences only at clause boundaries
    clause_chunks: list[tuple[int, int, str]] = []
    for s_start, s_end, s_txt in sentences:
        if len(s_txt) <= max_chunk_chars:
            clause_chunks.append((s_start, s_end, s_txt))
            continue
        parts = [p.strip() for p in _CLAUSE_BREAK_RE.split(s_txt) if p and p.strip()]
        if len(parts) <= 1:
            clause_chunks.append((s_start, s_end, s_txt))
            continue
        buf = ""
        cur_s = s_start
        for part in parts:
            cand = f"{buf} {part}".strip() if buf else part
            if len(cand) <= max(preferred_chunk_chars, max_chunk_chars) or not buf:
                buf = cand
            else:
                end_pos = min(s_end, cur_s + len(buf))
                clause_chunks.append((cur_s, end_pos, buf))
                cur_s = end_pos
                buf = part
        if buf:
            clause_chunks.append((cur_s, s_end, buf))

    # 3. Bound total chunk count cleanly without dropping critical warning tail silently
    warnings: list[str] = []
    if len(clause_chunks) > max_chunks:
        kept = clause_chunks[: max_chunks - 1]
        tail_start = clause_chunks[max_chunks - 1][0]
        tail_end = clause_chunks[-1][1]
        merged_tail = " ".join(c[2] for c in clause_chunks[max_chunks - 1 :])
        if len(merged_tail) > max_chunk_chars:
            merged_tail = merged_tail[: max(40, max_chunk_chars - 3)].rsplit(" ", 1)[0] + "..."
            warnings.append(f"Chunk count exceeded max_chunks={max_chunks}; tail bounded cleanly.")
        kept.append((tail_start, tail_end, merged_tail))
        return kept, warnings

    return clause_chunks, warnings
