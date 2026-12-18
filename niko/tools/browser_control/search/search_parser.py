"""Deterministic multilingual English, Hindi, and Hinglish search command parser."""

from __future__ import annotations

import re
from dataclasses import dataclass

_DEVA_ASSISTANT_RE = re.compile(r"^(?:हे\s+जार्विस|जार्विस)\s*[,:]?\s+(.+)$", re.UNICODE)

_MASK_TOKEN = "__QUOTED_SEGMENT__"
_QUOTE_BLOCK_RE = re.compile(r'"[^"]*"|\'[^\']*\'')

_FUTURE_SELECTION_RE = re.compile(
    r"^(?:"
    r"(?:open|select|play|watch)\s+(?:the\s+)?(?:first|1st|second|2nd|top)\s+(?:google|youtube)?\s*(?:search\s+)?(?:result|results|video|link)"
    r"|(?:click)\s+(?:the\s+)?(?:first|1st|second|2nd|top)\s+(?:google|youtube)\s+search\s+result"
    r"|(?:play)\s+.+\s+(?:on|in)\s+youtube"
    r"|(?:youtube|यूट्यूब)\s+(?:par|pe|पर)\s+(?:first|1st|pehla|पहला)\s+(?:video|result|वीडियो)\s+(?:chalao|play\s+karo|kholo|चलाओ|खोलो)"
    r")$",
    re.IGNORECASE,
)

_LAST_SEARCH_RE = re.compile(
    r"^(?:(?:show|what\s+was)\s+(?:my\s+)?)?last\s+(?:(google|youtube)\s+)?search(?:\s+(?:batao|dikhao))?$"
    r"|^maine\s+abhi\s+kya\s+search\s+kiya$"
    r"|^(?:meri|pichli)\s+(?:(google|youtube)\s+)?search\s+(?:batao|kya\s+thi)$",
    re.IGNORECASE,
)

_REPEAT_SEARCH_RE = re.compile(
    r"^(?:repeat\s+(?:the\s+)?last\s+search|search\s+again|last\s+search\s+(?:dobara|dubara|phir\s+se)\s+(?:karo|kar\s+do)|search\s+(?:dobara|dubara)\s+karo)$",
    re.IGNORECASE,
)

_CLEAR_SEARCH_RE = re.compile(
    r"^(?:clear\s+search\s+(?:context|state)|search\s+(?:context|state)\s+clear\s+(?:karo|kar\s+do))$",
    re.IGNORECASE,
)

_NEGATION_SEARCH_RE = re.compile(
    r"^(?:do\s+not|don't|dont|never|mat|nahi|na)\s+"
    r"|(?:search\s+mat\s+(?:karo|karna)|dhundo\s+mat|khojo\s+mat|सर्च\s+मत\s+करो|मत\s+खोजो|मत\s+ढूंढो|mat\s+search\s+karo|mat\s+khojo)\s*$",
    re.IGNORECASE,
)

_AMBIGUOUS_MULTI_PROVIDER_RE = re.compile(
    r"\b(?:google\s+(?:and|aur)\s+youtube|youtube\s+(?:and|aur)\s+google)\b"
    r"|गूगल\s+और\s+यूट्यूब|यूट्यूब\s+और\s+गूगल",
    re.IGNORECASE,
)

_COMPOUND_POST_ACTION_RE = re.compile(
    r"(?:\s+(?:and|aur|और)\s+(?:then\s+)?(?:play|open|click|download|select|send|watch|chalao|chala|kholo|khol|chalu|play\s+karo|करो)\b.*)"
    r"|(?:\s+(?:and|aur|और)\s+(?:the\s+)?(?:first|1st|second|pehla|पहला)\s+(?:video|result|pdf|link)\b.*)"
    r"|(?:&&|\|\||;\s*(?:open|play|click|download|exit|shutdown))",
    re.IGNORECASE,
)

_PROVIDER_ALIAS_MAP = {
    "google": "google",
    "गूगल": "google",
    "youtube": "youtube",
    "yt": "youtube",
    "यूट्यूब": "youtube",
}

_PROVIDER_TOKEN = r"(google|youtube|yt|गूगल|यूट्यूब)"

_INCOMPLETE_SEARCH_RE = re.compile(
    rf"^(?:"
    rf"(?:search|find|dhundo|khojo|खोजो|ढूंढो|सर्च\s+करो)"
    rf"|(?:search|find)\s+{_PROVIDER_TOKEN}(?:\s+for)?"
    rf"|{_PROVIDER_TOKEN}\s+(?:search|par|pe|mein|पर|में)\s*(?:search\s+karo|search\s+kar\s+do|dhundo|khojo|खोजो|ढूंढो|सर्च\s+करो)?"
    rf")$",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class SearchParseResult:
    matched: bool
    command_kind: str = "search"  # "search", "last_search", "repeat_search", "clear_search"
    provider_id: str | None = None
    explicit_provider: bool = False
    query: str | None = None
    browser_mode: str = "managed"
    dry_run: bool = False
    is_missing_query: bool = False
    is_ambiguous_provider: bool = False
    is_negated: bool = False
    is_compound: bool = False
    is_future_result_selection: bool = False
    error_code: str | None = None
    reason: str | None = None


def _mask_quotes(text: str) -> tuple[str, list[str]]:
    """Replace quoted segments with stable placeholders to protect literal inner words."""
    captured: list[str] = []

    def _repl(m: re.Match[str]) -> str:
        idx = len(captured)
        captured.append(m.group(0))
        return f"{_MASK_TOKEN}_{idx}_"

    return _QUOTE_BLOCK_RE.sub(_repl, text), captured


def _unmask_quotes(text: str, captured: list[str]) -> str:
    out = text
    for idx, val in enumerate(captured):
        out = out.replace(f"{_MASK_TOKEN}_{idx}_", val)
    return out


def _unwrap_outer_quotes(text: str) -> str:
    """Strip one matching pair of outer delimiter quotes if the entire payload was quoted."""
    s = text.strip()
    if len(s) >= 2 and s[0] == s[-1] and s[0] in {'"', "'"}:
        inner = s[1:-1]
        # Only unwrap if the same quote char doesn't close prematurely inside
        if s[0] not in inner:
            return inner
    return s


def _strip_outside_flags_and_mode(text: str, captured: list[str]) -> tuple[str, bool, str]:
    """Extract trailing/unquoted --dry-run, --default/--mode default, or normal-browser suffix."""
    dry_run = False
    mode = "managed"
    cur = text.strip()

    # Repeatedly strip unquoted trailing flags/mode phrases
    changed = True
    while changed:
        changed = False
        m_dry = re.search(r"(?:^|\s)--dry-run(?=\s|$)", cur, re.IGNORECASE)
        if m_dry:
            dry_run = True
            cur = (cur[: m_dry.start()] + " " + cur[m_dry.end() :]).strip()
            changed = True
            continue

        m_mode_flag = re.search(r"\s+--mode\s+(managed|default)\b", cur, re.IGNORECASE)
        if m_mode_flag:
            mode = m_mode_flag.group(1).lower()
            cur = (cur[: m_mode_flag.start()] + cur[m_mode_flag.end() :]).strip()
            changed = True
            continue

        m_def_flag = re.search(r"(?:^|\s)--default(?=\s|$)", cur, re.IGNORECASE)
        if m_def_flag:
            mode = "default"
            cur = (cur[: m_def_flag.start()] + " " + cur[m_def_flag.end() :]).strip()
            changed = True
            continue

        m_mode_suf = re.search(
            r"\s+(?:in\s+(?:the\s+)?(?:default|normal)\s+browser|normally)\s*$",
            cur,
            re.IGNORECASE,
        )
        if m_mode_suf:
            mode = "default"
            cur = cur[: m_mode_suf.start()].strip()
            changed = True

    return " ".join(cur.split()), dry_run, mode


def parse_search_command(raw_or_normalized: str) -> SearchParseResult:
    """Parse typed text deterministically for Google/YouTube search without destroying literal queries."""
    text = raw_or_normalized.strip()
    deva_m = _DEVA_ASSISTANT_RE.match(text)
    if deva_m and deva_m.group(1).strip():
        text = deva_m.group(1).strip()

    masked, captured = _mask_quotes(text)
    cleaned_masked, dry_run, browser_mode = _strip_outside_flags_and_mode(masked, captured)

    # 1. Explicit non-implemented result-selection / auto-play guard
    if _FUTURE_SELECTION_RE.match(cleaned_masked):
        return SearchParseResult(
            matched=True,
            is_future_result_selection=True,
            error_code="NOT_IMPLEMENTED",
            reason=(
                "Sir, main abhi search page open kar sakta hoon. Search result select aur play karne ki "
                "functionality Phase 03 Part 3.3/3.4 mein implement hogi."
            ),
        )

    # 2. Check negation strictly on unquoted structure
    if _NEGATION_SEARCH_RE.search(cleaned_masked):
        # Only intercept if it's actually a search instruction
        if re.search(r"\b(?:search|dhundo|khojo)\b|सर्च|खोजो|ढूंढो", cleaned_masked, re.IGNORECASE):
            return SearchParseResult(
                matched=True,
                is_negated=True,
                error_code="NEGATED_COMMAND",
                reason="Negated search request rejected safely; no search executed.",
            )

    # 3. Context commands (last search / repeat / clear)
    m_last = _LAST_SEARCH_RE.match(cleaned_masked)
    if m_last:
        prov = next((g.lower() for g in m_last.groups() if g), None)
        return SearchParseResult(
            matched=True,
            command_kind="last_search",
            provider_id=_PROVIDER_ALIAS_MAP.get(prov) if prov else None,
            explicit_provider=prov is not None,
        )

    if _REPEAT_SEARCH_RE.match(cleaned_masked):
        return SearchParseResult(
            matched=True,
            command_kind="repeat_search",
            browser_mode=browser_mode,
            dry_run=dry_run,
        )

    if _CLEAR_SEARCH_RE.match(cleaned_masked):
        return SearchParseResult(matched=True, command_kind="clear_search")

    # 4. Check explicit homepage command preservation (Part 3.1)
    if re.match(r"^(?:open|launch|visit)\s+(?:google|youtube|github|wikipedia|gmail)$", cleaned_masked, re.IGNORECASE):
        return SearchParseResult(matched=False)

    # Must look like a search intent on command structure
    looks_search = bool(
        re.match(r"^(?:search|find)\b", cleaned_masked, re.IGNORECASE)
        or re.match(rf"^{_PROVIDER_TOKEN}\s+(?:search|par|pe|mein|पर|में)\b", cleaned_masked, re.IGNORECASE)
        or re.search(r"(?:search\s+karo|search\s+kar\s+do|dhundo|khojo|सर्च\s+करो|खोजो|ढूंढो)\s*$", cleaned_masked, re.IGNORECASE)
        or re.match(r"^(?:google)\s+\S+", cleaned_masked, re.IGNORECASE)
    )
    if not looks_search:
        return SearchParseResult(matched=False)

    # 5. Ambiguous dual providers outside quotes
    if _AMBIGUOUS_MULTI_PROVIDER_RE.search(cleaned_masked):
        return SearchParseResult(
            matched=True,
            is_ambiguous_provider=True,
            error_code="UNSUPPORTED_COMPOUND_COMMAND",
            reason="Multiple search providers in one command are not supported. Please specify either Google or YouTube.",
        )

    # 6. Compound follow-up actions outside quotes
    if _COMPOUND_POST_ACTION_RE.search(cleaned_masked):
        return SearchParseResult(
            matched=True,
            is_compound=True,
            error_code="UNSUPPORTED_COMPOUND_COMMAND",
            reason=(
                "Unsupported compound search action. Search result selection and follow-up actions "
                "belong to Part 3.3+ and cannot be partially executed."
            ),
        )

    # 7. Incomplete / missing-query search commands
    m_inc = _INCOMPLETE_SEARCH_RE.match(cleaned_masked)
    if m_inc:
        prov_tok = next((g for g in m_inc.groups() if g), None)
        prov_id = _PROVIDER_ALIAS_MAP.get(prov_tok.lower()) if prov_tok else None
        return SearchParseResult(
            matched=True,
            provider_id=prov_id,
            explicit_provider=prov_id is not None,
            browser_mode=browser_mode,
            dry_run=dry_run,
            is_missing_query=True,
            error_code="SEARCH_QUERY_MISSING",
            reason=(
                f"Sir, {prov_id.title() if prov_id else 'web'} par kya search karna hai?"
            ),
        )

    # 8. Extract provider & literal query across ordered anchored EN / Hinglish / Hindi patterns
    prov_id: str | None = None
    explicit = False
    raw_query_masked: str | None = None

    patterns: list[tuple[re.Pattern[str], int | None, int, str | None]] = [
        # EN: "search Google for <q>" / "find on YouTube for <q>"
        (re.compile(rf"^(?:search|find)\s+{_PROVIDER_TOKEN}\s+(?:for\s+)?(.+)$", re.IGNORECASE), 1, 2, None),
        # EN: "search for <q> on Google" / "search <q> on YouTube" / "find <q> on Google"
        (re.compile(rf"^(?:search|find)\s+(?:for\s+)?(.+?)\s+(?:on|in)\s+{_PROVIDER_TOKEN}$", re.IGNORECASE), 2, 1, None),
        # EN: "Google search <q>" / "YouTube search <q>"
        (re.compile(rf"^{_PROVIDER_TOKEN}\s+search\s+(?:for\s+)?(.+)$", re.IGNORECASE), 1, 2, None),
        # Hinglish/Hindi: "Google par <q> search karo / dhundo / khojo" | "गूगल पर <q> खोजो / सर्च करो"
        (
            re.compile(
                rf"^{_PROVIDER_TOKEN}\s+(?:par|pe|mein|पर|में)\s+(.+?)\s+(?:search\s+kar\s+do|search\s+karo|dhundo|khojo|सर्च\s+करो|सर्च\s+कर\s+दो|खोजो|ढूंढो)$",
                re.IGNORECASE,
            ),
            1,
            2,
            None,
        ),
        # Hinglish/Hindi suffix provider: "<q> Google par search karo / khojo" | "<q> यूट्यूब पर खोजो"
        (
            re.compile(
                rf"^(.+?)\s+{_PROVIDER_TOKEN}\s+(?:par|pe|mein|पर|में)\s+(?:search\s+kar\s+do|search\s+karo|dhundo|khojo|सर्च\s+करो|सर्च\s+कर\s+दो|खोजो|ढूंढो)$",
                re.IGNORECASE,
            ),
            2,
            1,
            None,
        ),
        # Hinglish/Hindi generic without provider: "<q> search karo / dhundo / khojo" | "<q> खोजो / सर्च करो"
        (
            re.compile(
                r"^(.+?)\s+(?:search\s+kar\s+do|search\s+karo|dhundo|khojo|सर्च\s+करो|सर्च\s+कर\s+दो|खोजो|ढूंढो)$",
                re.IGNORECASE,
            ),
            None,
            1,
            None,
        ),
        # EN: "google <q>" (explicit Google prefix shorthand; never hijack 'google chrome kholo')
        (re.compile(r"^google\s+(?!chrome\b|kholo\b|status\b|website\b|homepage\b|par\b|pe\b|mein\b|search\b)(.+)$", re.IGNORECASE), None, 1, "google"),
        # EN default provider: "search for <q>" / "search <q>"
        (re.compile(r"^search\s+(?:for\s+)?(.+)$", re.IGNORECASE), None, 1, None),
    ]

    for pat, p_grp, q_grp, fixed_prov in patterns:
        m = pat.match(cleaned_masked)
        if not m:
            continue
        if p_grp is not None:
            p_raw = m.group(p_grp).strip().lower()
            prov_id = _PROVIDER_ALIAS_MAP.get(p_raw)
            explicit = prov_id is not None
        elif fixed_prov is not None:
            prov_id = fixed_prov
            explicit = True
        raw_query_masked = m.group(q_grp).strip()
        break

    if raw_query_masked is None:
        return SearchParseResult(matched=False)

    restored_query = _unmask_quotes(raw_query_masked, captured)
    final_query = _unwrap_outer_quotes(restored_query).strip()
    if not final_query:
        return SearchParseResult(
            matched=True,
            provider_id=prov_id,
            explicit_provider=explicit,
            browser_mode=browser_mode,
            dry_run=dry_run,
            is_missing_query=True,
            error_code="SEARCH_QUERY_MISSING",
            reason=f"Sir, {prov_id.title() if prov_id else 'web'} par kya search karna hai?",
        )

    return SearchParseResult(
        matched=True,
        command_kind="search",
        provider_id=prov_id,
        explicit_provider=explicit,
        query=final_query,
        browser_mode=browser_mode,
        dry_run=dry_run,
    )
