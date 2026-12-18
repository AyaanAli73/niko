"""Deterministic EN/HI/Hinglish command parser for Part 4.4 document & PDF operations."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

_QUOTE_RE = re.compile(r'"[^"]*"|\'[^\']*\'')
_MASK_PREFIX = "__DCQ_"

_ORDINALS: dict[str, int] = {
    "first": 1,
    "1st": 1,
    "pehla": 1,
    "pehli": 1,
    "पहली": 1,
    "पहला": 1,
    "second": 2,
    "2nd": 2,
    "dusra": 2,
    "dusri": 2,
    "दूसरी": 2,
    "दूसरा": 2,
    "third": 3,
    "3rd": 3,
    "teesra": 3,
    "teesri": 3,
    "तीसरी": 3,
    "तीसरा": 3,
    "fourth": 4,
    "4th": 4,
    "fifth": 5,
    "5th": 5,
}

_STOP_PDF_RE = re.compile(
    r"^(?:stop\s+(?:pdf|document)\s+(?:extraction|reading|search)|(?:pdf|document)\s+reading\s+rok\s+do|पीडीएफ\s+पढ़ना\s+रोक\s+दो)$",
    re.IGNORECASE,
)

_COMPOUND_DOC_RE = re.compile(
    r"(?:\s+(?:and\s+then|then)\s+|&&|\|\||;|,\s*(?:extract|upload|delete|remove|edit|open|send)\b|\s+and\s+(?:extract|upload|delete|remove|send|run|execute|edit)\b)",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class DocumentCommandParseResult:
    matched: bool
    command_id: str = ""
    payload: dict[str, Any] = field(default_factory=dict)
    dry_run: bool = False
    is_compound: bool = False
    is_stop_request: bool = False
    reason: str | None = None


def _mask_quotes(text: str) -> tuple[str, list[str]]:
    captured: list[str] = []

    def _repl(m: re.Match[str]) -> str:
        idx = len(captured)
        captured.append(m.group(0))
        return f"{_MASK_PREFIX}{idx}_"

    return _QUOTE_RE.sub(_repl, text), captured


def _unwrap_literal(token: str, captured: list[str]) -> str:
    raw = token.strip()
    for idx, val in enumerate(captured):
        raw = raw.replace(f"{_MASK_PREFIX}{idx}_", val)
    raw = raw.strip()
    if len(raw) >= 2 and raw[0] == raw[-1] and raw[0] in {'"', "'"}:
        return raw[1:-1]
    return raw


def _parse_ordinal(tok: str) -> int | None:
    low = tok.strip().lower()
    if low in _ORDINALS:
        return _ORDINALS[low]
    if low.isdigit():
        return int(low)
    return None


def parse_document_command(raw_or_normalized: str) -> DocumentCommandParseResult:
    """Parse Part 4.4 English, Hindi, and Hinglish document-opening and PDF commands."""
    raw = " ".join(raw_or_normalized.strip().split())
    if not raw:
        return DocumentCommandParseResult(matched=False)

    dry_run = False
    if raw.lower().endswith(" --dry-run"):
        dry_run = True
        cleaned = raw[: -len(" --dry-run")].strip()
    elif "--dry-run " in raw.lower():
        dry_run = True
        cleaned = re.sub(r"\s+--dry-run\b", "", raw, flags=re.IGNORECASE).strip()
    else:
        cleaned = raw

    masked, captured = _mask_quotes(cleaned)

    if _STOP_PDF_RE.match(masked):
        return DocumentCommandParseResult(matched=True, is_stop_request=True, dry_run=dry_run)

    # Reject unsafe compound document chains outside quotes
    if _COMPOUND_DOC_RE.search(masked):
        if re.search(r"\b(pdf|document|file|notes?\.txt|extract)\b", masked, re.IGNORECASE):
            return DocumentCommandParseResult(
                matched=True,
                is_compound=True,
                reason="Compound document operations (e.g. extract and upload/delete) are blocked for safety.",
            )
        return DocumentCommandParseResult(matched=False)

    # 1. Context status / clear
    if re.match(r"^(?:show\s+current\s+document|current\s+document\s+batao|documents\s+status)$", masked, re.IGNORECASE):
        return DocumentCommandParseResult(matched=True, command_id="documents.status", payload={}, dry_run=dry_run)
    if re.match(r"^(?:clear\s+document\s+context|documents\s+clear_context)$", masked, re.IGNORECASE):
        return DocumentCommandParseResult(matched=True, command_id="documents.clear_context", payload={}, dry_run=dry_run)
    if re.match(r"^(?:list\s+document\s+viewers|inspect\s+viewers|documents\s+inspect_viewers)$", masked, re.IGNORECASE):
        return DocumentCommandParseResult(matched=True, command_id="documents.inspect_viewers", payload={}, dry_run=dry_run)

    # 2. PDF Page Count
    if re.match(
        r"^(?:how\s+many\s+pages\s+are\s+in\s+(?:this|the|current)\s+pdf\??|show\s+page\s+count(?:\s+of\s+(?:this|the|current)\s+pdf)?|(?:is\s+)?pdf\s+mein\s+kitne\s+pages\s+hain\??|पीडीएफ\s+में\s+कितने\s+पेज\s+हैं\??)$",
        masked,
        re.IGNORECASE,
    ):
        return DocumentCommandParseResult(
            matched=True,
            command_id="documents.pdf_page_count",
            payload={"document": "current"},
            dry_run=dry_run,
        )

    # 3. PDF Metadata / Encryption check
    if re.match(
        r"^(?:is\s+(?:this|the)\s+pdf\s+encrypted\??|pdf\s+password\s+protected\s+hai\s+kya\??|is\s+pdf\s+ki\s+details\s+batao|पीडीएफ\s+की\s+जानकारी\s+बताओ|(?:show|get)\s+pdf\s+metadata)$",
        masked,
        re.IGNORECASE,
    ):
        return DocumentCommandParseResult(
            matched=True,
            command_id="documents.pdf_metadata",
            payload={"document": "current"},
            dry_run=dry_run,
        )

    # Basic Document Metadata
    if re.match(r"^(?:show\s+document\s+metadata|document\s+metadata\s+batao)$", masked, re.IGNORECASE):
        return DocumentCommandParseResult(
            matched=True,
            command_id="documents.get_metadata",
            payload={"document": "current"},
            dry_run=dry_run,
        )

    # 4. PDF Page-Range / Single-Page Extraction
    # EN: "Extract/Read pages 2 to 5 (of/from this PDF)" / "Extract/Read page 2 (of/from this PDF)"
    m_ext_rng = re.match(
        r"^(?:extract|read)\s+pages\s+(\d+)\s+(?:to|-)\s+(\d+)(?:\s+(?:of|from)\s+(?:this|the|current)\s+pdf)?$",
        masked,
        re.IGNORECASE,
    )
    if m_ext_rng:
        return DocumentCommandParseResult(
            matched=True,
            command_id="documents.pdf_extract_text",
            payload={"document": "current", "start_page": int(m_ext_rng.group(1)), "end_page": int(m_ext_rng.group(2))},
            dry_run=dry_run,
        )

    m_ext_pg = re.match(
        r"^(?:extract|read)\s+page\s+(\d+)(?:\s+(?:of|from)\s+(?:this|the|current)\s+pdf)?$",
        masked,
        re.IGNORECASE,
    )
    if m_ext_pg:
        return DocumentCommandParseResult(
            matched=True,
            command_id="documents.pdf_extract_text",
            payload={"document": "current", "page": int(m_ext_pg.group(1))},
            dry_run=dry_run,
        )

    # Hinglish range: "PDF ke page 2 se 5 tak ka text dikhao"
    m_hi_rng = re.match(
        r"^(?:is\s+)?pdf\s+ke\s+page\s+(\d+)\s+se\s+(\d+)\s+tak\s+ka\s+text\s+dikhao$",
        masked,
        re.IGNORECASE,
    )
    if m_hi_rng:
        return DocumentCommandParseResult(
            matched=True,
            command_id="documents.pdf_extract_text",
            payload={"document": "current", "start_page": int(m_hi_rng.group(1)), "end_page": int(m_hi_rng.group(2))},
            dry_run=dry_run,
        )

    # Hinglish/Hindi single page: "PDF ka second page dikhao", "Is PDF ke page 2 se text padho", "इस पीडीएफ का पेज 2 पढ़ो"
    m_hi_pg = re.match(
        r"^(?:(?:is\s+)?pdf\s+ka\s+)?(\S+)\s+(?:page|पेज)\s+(?:ka\s+text\s+dikhao|dikhao|का\s+टेक्स्ट\s+दिखाओ)$",
        masked,
        re.IGNORECASE,
    )
    if m_hi_pg:
        pg = _parse_ordinal(m_hi_pg.group(1))
        if pg is not None:
            return DocumentCommandParseResult(
                matched=True,
                command_id="documents.pdf_extract_text",
                payload={"document": "current", "page": pg},
                dry_run=dry_run,
            )

    m_hi_pg_num = re.match(
        r"^(?:(?:is|इस)\s+)?(?:pdf|पीडीएफ)\s+(?:ke|ka|के|का)\s+(?:page|पेज)\s+(\d+)\s+(?:se\s+text\s+padho|ka\s+text\s+(?:dikhao|padho)|padho|पढ़ो)$",
        masked,
        re.IGNORECASE,
    )
    if m_hi_pg_num:
        return DocumentCommandParseResult(
            matched=True,
            command_id="documents.pdf_extract_text",
            payload={"document": "current", "page": int(m_hi_pg_num.group(1))},
            dry_run=dry_run,
        )

    # 5. PDF Text Search
    # EN: "Find <q> in this PDF" / "Search for <q> in this PDF"
    m_src_en = re.match(
        r"^(?:find|search(?:\s+for)?)\s+(.+?)\s+(?:in|inside)\s+(?:this|the|current)\s+pdf$",
        masked,
        re.IGNORECASE,
    )
    if m_src_en:
        q = _unwrap_literal(m_src_en.group(1), captured)
        return DocumentCommandParseResult(
            matched=True,
            command_id="documents.pdf_search",
            payload={"document": "current", "query": q},
            dry_run=dry_run,
        )

    # Hinglish: "(Is )?PDF mein <q> (word )?(dhundo|search karo)" / "पीडीएफ में <q> खोजो"
    m_src_hi = re.match(
        r"^(?:(?:is|इस)\s+)?(?:pdf|पीडीएफ)\s+(?:mein|में)\s+(.+?)\s+(?:word\s+)?(?:dhundo|search\s+karo|khojo|खोजो)$",
        masked,
        re.IGNORECASE,
    )
    if m_src_hi:
        q = _unwrap_literal(m_src_hi.group(1), captured)
        return DocumentCommandParseResult(
            matched=True,
            command_id="documents.pdf_search",
            payload={"document": "current", "query": q},
            dry_run=dry_run,
        )

    # 6. DOCUMENT OPENING (strictly non-app targets with index, .pdf/.txt/.md filename, or "this PDF")
    # EN explicit viewer: "Open this PDF in Chrome", "Open first PDF in Chrome", "Open notes.txt in Notepad"
    m_open_viewer_en = re.match(
        r"^open\s+(?:(?:this|current)\s+(pdf|document)|(?:the\s+)?(\S+)\s+(?:pdf|document)|([^\s]+\.(?:pdf|txt|md)))\s+(?:in|with)\s+(.+)$",
        masked,
        re.IGNORECASE,
    )
    if m_open_viewer_en:
        ord_tok = m_open_viewer_en.group(2)
        fname = m_open_viewer_en.group(3)
        viewer = _unwrap_literal(m_open_viewer_en.group(4), captured)
        payload: dict[str, Any] = {"viewer": viewer}
        if fname:
            payload["relative_path"] = _unwrap_literal(fname, captured)
        elif ord_tok and _parse_ordinal(ord_tok) is not None:
            payload["index"] = _parse_ordinal(ord_tok)
        else:
            payload["document"] = "current"
        return DocumentCommandParseResult(matched=True, command_id="documents.open", payload=payload, dry_run=dry_run)

    # Hinglish explicit viewer: "Downloads mein Notes.txt Notepad mein kholo", "Is PDF ko Chrome mein kholo"
    m_open_viewer_hi = re.match(
        r"^(?:(?:(downloads|documents|desktop)\s+(?:mein|se|में(?:\s+से)?)\s+)?(?:is\s+pdf\s+ko|(?:(\S+)\s+(?:pdf|पीडीएफ))|([^\s]+\.(?:pdf|txt|md)))\s+(.+?)\s+(?:mein|par|में)\s+(?:kholo|open\s+karo|खोलो))$",
        masked,
        re.IGNORECASE,
    )
    if m_open_viewer_hi:
        root_tok = m_open_viewer_hi.group(1)
        ord_tok = m_open_viewer_hi.group(2)
        fname = m_open_viewer_hi.group(3)
        viewer = _unwrap_literal(m_open_viewer_hi.group(4), captured)
        payload = {"viewer": viewer}
        if root_tok:
            payload["root"] = root_tok.lower()
        if ord_tok and _parse_ordinal(ord_tok) is not None:
            payload["index"] = _parse_ordinal(ord_tok)
        elif fname:
            payload["relative_path"] = _unwrap_literal(fname, captured)
        else:
            payload["document"] = "current"
        return DocumentCommandParseResult(matched=True, command_id="documents.open", payload=payload, dry_run=dry_run)

    # HI/Hinglish scoped index open without explicit viewer: "डाउनलोड्स में से पहला पीडीएफ खोलो"
    m_open_root_idx_hi = re.match(
        r"^(downloads|documents|desktop|डाउनलोड्स|डॉक्यूमेंट्स)\s+(?:mein\s+se|mein|में(?:\s+से)?)\s+(\S+)\s+(?:pdf|file|document|पीडीएफ|फाइल)\s+(?:kholo|open\s+karo|खोलो)$",
        masked,
        re.IGNORECASE,
    )
    if m_open_root_idx_hi:
        idx = _parse_ordinal(m_open_root_idx_hi.group(2))
        if idx is not None:
            return DocumentCommandParseResult(
                matched=True,
                command_id="documents.open",
                payload={"index": idx},
                dry_run=dry_run,
            )

    # EN index/file open: "Open first PDF", "Open document 2", "Open PDF 1"
    m_open_idx_en = re.match(
        r"^open\s+(?:(?:the\s+)?(\S+)\s+(?:pdf|document)|(?:pdf|document)\s+(\d+)|([^\s]+\.(?:pdf|txt|md)))$",
        masked,
        re.IGNORECASE,
    )
    if m_open_idx_en:
        ord_or_num = m_open_idx_en.group(1) or m_open_idx_en.group(2)
        fname = m_open_idx_en.group(3)
        if ord_or_num:
            idx = _parse_ordinal(ord_or_num)
            if idx is not None:
                return DocumentCommandParseResult(
                    matched=True,
                    command_id="documents.open",
                    payload={"index": idx},
                    dry_run=dry_run,
                )
        elif fname:
            return DocumentCommandParseResult(
                matched=True,
                command_id="documents.open",
                payload={"relative_path": _unwrap_literal(fname, captured)},
                dry_run=dry_run,
            )

    # HI/Hinglish index/file open: "First PDF kholo", "Second file open karo", "पहली पीडीएफ खोलो", "दूसरी फाइल खोलो"
    m_open_idx_hi = re.match(
        r"^(\S+)\s+(?:pdf|file|document|पीडीएफ|फाइल)\s+(?:kholo|open\s+karo|खोलो)$",
        masked,
        re.IGNORECASE,
    )
    if m_open_idx_hi:
        idx = _parse_ordinal(m_open_idx_hi.group(1))
        if idx is not None:
            return DocumentCommandParseResult(
                matched=True,
                command_id="documents.open",
                payload={"index": idx},
                dry_run=dry_run,
            )

    return DocumentCommandParseResult(matched=False)
