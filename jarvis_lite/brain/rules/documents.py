"""Deterministic multilingual rules for registered document opening and PDF inspection."""

from __future__ import annotations

import re
from typing import Any

from jarvis_lite.brain.argument_parser import detect_script_locale, restore_literal_argument
from jarvis_lite.brain.models import MatchConfidenceClass, NormalizedCommand
from jarvis_lite.brain.rule_registry import RuleDefinition, RuleMatchOutcome, RuleRegistry
from jarvis_lite.tools.document_control.document_command_parser import parse_document_command

_PDF_COUNT_RE = re.compile(
    r"^(?:(?:is\s+|current\s+|this\s+)?pdf\s+mein\s+kitne\s+pages\s+hain|how\s+many\s+pages\s+(?:(?:are\s+)?in\s+(?:this|the)\s+pdf|in\s+pdf)|pdf\s+page\s+count)$",
    re.IGNORECASE,
)
_PDF_EXTRACT_PAGE_RE = re.compile(
    r"^(?:page\s+(\S+)\s+ka\s+text\s+(?:dikhao|batao|nikalo|read\s+karo)|(?:extract|read)\s+page\s+(\S+)(?:\s+(?:of|from)\s+(?:this\s+|the\s+)?pdf)?)$",
    re.IGNORECASE,
)
_PDF_SEARCH_LIT_RE = re.compile(
    r"^(?:pdf\s+mein\s+(__BQL_\d+__|\S+)\s+(?:search|find|dhundo|khojo)(?:\s+karo)?|(?:search|find)\s+(__BQL_\d+__|\S+)\s+in\s+(?:this\s+|the\s+)?pdf)$",
    re.IGNORECASE,
)
_DOC_STATUS_RE = re.compile(r"^(?:document\s+status|active\s+document\s+status)$", re.IGNORECASE)


def _match_documents(cmd: NormalizedCommand, deps: dict[str, Any]) -> RuleMatchOutcome | None:
    text = cmd.masked_representation
    loc = detect_script_locale(text)

    if _DOC_STATUS_RE.match(text):
        return RuleMatchOutcome(
            rule_id="documents_status",
            intent_id="document.status",
            locale=loc,
            tool_id="documents.status",
            arguments={},
            confidence_class=MatchConfidenceClass.EXACT,
            evidence_reasons=("document_status_matched",),
        )

    if _PDF_COUNT_RE.match(text):
        return RuleMatchOutcome(
            rule_id="documents_pdf_page_count",
            intent_id="document.page_count",
            locale=loc,
            tool_id="documents.pdf_page_count",
            arguments={},
            confidence_class=MatchConfidenceClass.STRONG_RULE_MATCH,
            evidence_reasons=("pdf_page_count_matched",),
        )

    m_ext = _PDF_EXTRACT_PAGE_RE.match(text)
    if m_ext:
        raw_page = (m_ext.group(1) or m_ext.group(2) or "").strip()
        pnum = deps["numbers"].parse_number(raw_page, min_value=1, max_value=1000, integer_only=True)
        if not pnum.valid:
            return RuleMatchOutcome(
                rule_id="documents_pdf_extract_text",
                intent_id="document.extract",
                locale=loc,
                tool_id="documents.pdf_extract_text",
                confidence_class=MatchConfidenceClass.INCOMPLETE_MATCH,
                invalid_argument=True,
                error_code=pnum.error_code or "INVALID_ARGUMENT",
                error_message=pnum.reason or "Page number must be a positive integer.",
            )
        return RuleMatchOutcome(
            rule_id="documents_pdf_extract_text",
            intent_id="document.extract",
            locale=loc,
            tool_id="documents.pdf_extract_text",
            arguments={"page": pnum.value},
            confidence_class=MatchConfidenceClass.STRONG_RULE_MATCH,
            evidence_reasons=("pdf_extract_page_matched", f"page={pnum.value}"),
        )

    m_srch = _PDF_SEARCH_LIT_RE.match(text)
    if m_srch:
        tok = m_srch.group(1) or m_srch.group(2) or ""
        q = restore_literal_argument(tok, cmd)
        return RuleMatchOutcome(
            rule_id="documents_pdf_search",
            intent_id="document.search",
            locale=loc,
            tool_id="documents.pdf_search",
            arguments={"query": q},
            confidence_class=MatchConfidenceClass.STRONG_RULE_MATCH,
            evidence_reasons=("pdf_search_literal_preserved",),
        )

    doc_res = parse_document_command(cmd.command_representation)
    if not doc_res.matched:
        return None
    if doc_res.is_stop_request:
        return RuleMatchOutcome(
            rule_id="documents_stop",
            intent_id="assistant.stop",
            locale=loc,
            tool_id="automation.stop",
            confidence_class=MatchConfidenceClass.EXACT,
        )
    if doc_res.is_compound:
        return RuleMatchOutcome(
            rule_id="documents_compound",
            intent_id="document.open",
            locale=loc,
            confidence_class=MatchConfidenceClass.NO_MATCH,
            error_code="COMPOUND_COMMAND_UNSUPPORTED",
            unsupported_reason=doc_res.reason or "Compound document operations are blocked.",
        )

    intent_map = {
        "documents.open": "document.open",
        "documents.get_metadata": "document.metadata",
        "documents.pdf_page_count": "document.page_count",
        "documents.pdf_extract_text": "document.extract",
        "documents.pdf_search": "document.search",
        "documents.status": "document.status",
    }
    iid = intent_map.get(doc_res.command_id)
    if not iid:
        return None
    return RuleMatchOutcome(
        rule_id=doc_res.command_id.replace(".", "_"),
        intent_id=iid,
        locale=loc,
        tool_id=doc_res.command_id,
        arguments=dict(doc_res.payload),
        confidence_class=MatchConfidenceClass.STRONG_RULE_MATCH,
        evidence_reasons=("document_command_parsed",),
    )


def register_document_rules(registry: RuleRegistry) -> None:
    for rid, iid, tid in (
        ("documents_open", "document.open", "documents.open"),
        ("documents_get_metadata", "document.metadata", "documents.get_metadata"),
        ("documents_pdf_page_count", "document.page_count", "documents.pdf_page_count"),
        ("documents_pdf_extract_text", "document.extract", "documents.pdf_extract_text"),
        ("documents_pdf_search", "document.search", "documents.pdf_search"),
        ("documents_status", "document.status", "documents.status"),
    ):
        registry.register(
            RuleDefinition(
                rule_id=rid,
                intent_id=iid,
                locale="multilingual",
                pattern_summary=f"Document / PDF rule ({tid})",
                supported_aliases=(),
                target_tool_id=tid,
                required_slots=(),
                priority=865,
                specificity=88,
                matcher=_match_documents,
            )
        )
