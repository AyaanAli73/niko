"""Deterministic literal-span extractor protecting search queries, typed content, filenames, and URLs."""

from __future__ import annotations

import re

from jarvis_lite.brain.literal_parser import MalformedQuoteError, extract_quoted_spans
from jarvis_lite.voice.normalization.models import LiteralSpan

# Spoken spelling ambiguity hints (NEVER silently replace raw literal; emit reviewed candidate + review_required)
_SPOKEN_SYMBOL_CANDIDATES: tuple[tuple[re.Pattern[str], str, str], ...] = (
    (re.compile(r"\bC\s+plus\s+plus\b", re.IGNORECASE), "C++", "Replace 'C plus plus' with 'C++'"),
    (re.compile(r"\bC\s+sharp\b", re.IGNORECASE), "C#", "Replace 'C sharp' with 'C#'"),
    (re.compile(r"\bF\s+sharp\b", re.IGNORECASE), "F#", "Replace 'F sharp' with 'F#'"),
    (re.compile(r"\bdot\s+net\b", re.IGNORECASE), ".NET", "Replace 'dot net' with '.NET'"),
)

# Unquoted voice search grammar patterns (extract exact query literal span)
_UNQUOTED_SEARCH_PATTERNS: tuple[tuple[re.Pattern[str], int], ...] = (
    # "search Google for ..." / "search YouTube for ..." / "find ... on YouTube"
    (re.compile(r"^(?:search|find)\s+(?:google|youtube|yt|गूगल|यूट्यूब)\s+(?:for\s+)?(.+)$", re.IGNORECASE), 1),
    (re.compile(r"^(?:search|find)\s+(?:for\s+)?(.+?)\s+(?:on|in)\s+(?:google|youtube|yt|गूगल|यूट्यूब)$", re.IGNORECASE), 1),
    # "YouTube par Blender animation tutorial search karo" | "यूट्यूब पर Blender animation tutorial सर्च करो"
    (
        re.compile(
            r"^(?:google|youtube|yt|गूगल|यूट्यूब)\s+(?:par|pe|mein|पर|में)\s+(.+?)\s+(?:search\s+kar\s+do|search\s+karo|dhundo|dhundho|khojo|सर्च\s+करो|सर्च\s+कर\s+दो|खोजो|ढूंढो)$",
            re.IGNORECASE,
        ),
        1,
    ),
    # "Blender animation tutorial YouTube par search karo"
    (
        re.compile(
            r"^(.+?)\s+(?:google|youtube|yt|गूगल|यूट्यूब)\s+(?:par|pe|mein|पर|में)\s+(?:search\s+kar\s+do|search\s+karo|dhundo|dhundho|khojo|सर्च\s+करो|खोजो|ढूंढो)$",
            re.IGNORECASE,
        ),
        1,
    ),
)

# Unquoted GUI typing / file writing patterns ("Notepad mein Hello World likho")
_UNQUOTED_TYPE_PATTERNS: tuple[tuple[re.Pattern[str], int], ...] = (
    (
        re.compile(
            r"^(?:type|write)\s+(.+?)\s+(?:into|in|to)\s+(?:notepad|note\s+pad|नोटपैड|vscode|vs\s+code|वीएस\s*कोड|wordpad|[\w.\-]+\.(?:txt|md))$",
            re.IGNORECASE,
        ),
        1,
    ),
    (
        re.compile(
            r"^(?:notepad|note\s+pad|नोटपैड|vscode|vs\s+code|वीएस\s*कोड|[\w.\-]+\.(?:txt|md))\s+(?:mein|में|par|पर)\s+(.+?)\s+(?:type\s+kar\s+do|type\s+karo|likho|likh\s+do|टाइप\s+करो|लिखो)$",
            re.IGNORECASE,
        ),
        1,
    ),
)

_URL_RE = re.compile(r"https?://[^\s,।॥?!]+", re.IGNORECASE)
_EMAIL_RE = re.compile(r"[A-Za-z0-9_.+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_FILENAME_RE = re.compile(r"\b[A-Za-z0-9_\u0900-\u097F-]+\.[A-Za-z0-9]{1,8}\b")


def _spelling_candidates_for(text: str) -> tuple[str, ...]:
    cands: list[str] = []
    for pat, repl, _desc in _SPOKEN_SYMBOL_CANDIDATES:
        if pat.search(text):
            cands.append(pat.sub(repl, text))
    return tuple(dict.fromkeys(cands))


def extract_protected_literal_spans(
    working_text: str,
    *,
    raw_offset_base: int = 0,
) -> tuple[tuple[LiteralSpan, ...], tuple[str, ...]]:
    """Extract quoted and unquoted literal payloads while retaining exact source spans."""
    spans: list[LiteralSpan] = []
    warnings: list[str] = []
    occupied: list[tuple[int, int]] = []

    # 1. Explicit quoted spans (highest authority)
    try:
        q_spans = extract_quoted_spans(working_text)
        for q in q_spans:
            cands = _spelling_candidates_for(q.literal_value)
            spans.append(
                LiteralSpan(
                    kind="quoted_literal",
                    raw_text=q.raw_with_quotes,
                    protected_value=q.literal_value,
                    start_offset=raw_offset_base + q.start_offset,
                    end_offset=raw_offset_base + q.end_offset,
                    quoted=True,
                    spelling_candidates=cands,
                    review_required=bool(cands),
                )
            )
            occupied.append((q.start_offset, q.end_offset))
    except MalformedQuoteError:
        warnings.append("Unbalanced quotation marks in transcript; review literal boundaries.")

    # 2. Unquoted search query literals (only if whole query isn't already covered by quotes)
    clean_strip = working_text.strip()
    for pat, grp in _UNQUOTED_SEARCH_PATTERNS:
        m = pat.match(clean_strip)
        if m:
            s, e = m.start(grp), m.end(grp)
            val = clean_strip[s:e].strip()
            if val and not any(not (e <= os_ or s >= oe) for os_, oe in occupied):
                cands = _spelling_candidates_for(val)
                spans.append(
                    LiteralSpan(
                        kind="search_query",
                        raw_text=val,
                        protected_value=val,
                        start_offset=raw_offset_base + s,
                        end_offset=raw_offset_base + e,
                        quoted=False,
                        spelling_candidates=cands,
                        review_required=bool(cands),
                    )
                )
                occupied.append((s, e))
            break

    # 3. Unquoted GUI typing / write text literals ("Notepad mein Hello World likho")
    if not any(sp.kind in {"search_query", "quoted_literal"} for sp in spans):
        for pat, grp in _UNQUOTED_TYPE_PATTERNS:
            m = pat.match(clean_strip)
            if m:
                s, e = m.start(grp), m.end(grp)
                val = clean_strip[s:e].strip()
                if val and not any(not (e <= os_ or s >= oe) for os_, oe in occupied):
                    cands = _spelling_candidates_for(val)
                    spans.append(
                        LiteralSpan(
                            kind="typed_text",
                            raw_text=val,
                            protected_value=val,
                            start_offset=raw_offset_base + s,
                            end_offset=raw_offset_base + e,
                            quoted=False,
                            spelling_candidates=cands,
                            review_required=True,  # Unquoted voice typing always requires spelling review
                        )
                    )
                    occupied.append((s, e))
                break

    # 4. URLs, emails, and explicit dotted filenames outside already covered spans
    for pat, kind in ((_URL_RE, "url"), (_EMAIL_RE, "email"), (_FILENAME_RE, "filename")):
        for m in pat.finditer(working_text):
            s, e = m.span()
            if any(not (e <= os_ or s >= oe) for os_, oe in occupied):
                continue
            val = working_text[s:e]
            spans.append(
                LiteralSpan(
                    kind=kind,
                    raw_text=val,
                    protected_value=val,
                    start_offset=raw_offset_base + s,
                    end_offset=raw_offset_base + e,
                    quoted=False,
                    review_required=(kind == "filename"),
                )
            )
            occupied.append((s, e))

    spans.sort(key=lambda sp: sp.start_offset)
    return tuple(spans), tuple(warnings)
