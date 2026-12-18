"""Deterministic multilingual rules for safe plain-text file editing and Unicode GUI typing."""

from __future__ import annotations

import re
from typing import Any

from jarvis_lite.brain.argument_parser import detect_script_locale, restore_literal_argument
from jarvis_lite.brain.clarification import build_clarification
from jarvis_lite.brain.models import MatchConfidenceClass, NormalizedCommand
from jarvis_lite.brain.rule_registry import RuleDefinition, RuleMatchOutcome, RuleRegistry
from jarvis_lite.tools.file_control.editing.text_command_parser import parse_text_command

_GUI_TYPE_EN_RE = re.compile(
    r"^(?:type|enter)\s+(__BQL_\d+__)\s+(?:into|in)\s+(.+)$",
    re.IGNORECASE,
)
_GUI_TYPE_HI_RE = re.compile(
    r"^(.+?)\s+(?:mein|में)\s+(__BQL_\d+__)\s+(?:type\s+karo|type\s+kar\s+do|likho|टाइप\s+करो|लिखो)$",
    re.IGNORECASE,
)

_FILE_APPEND_RE = re.compile(
    r"^(?:(__BQL_\d+__|[\w.\-]+\.(?:txt|md))\s+ke\s+end\s+mein\s+(__BQL_\d+__)\s+(?:add\s+karo|jodo|likho|append\s+karo)"
    r"|(?:append|add)\s+(__BQL_\d+__)\s+(?:to|at\s+the\s+end\s+of)\s+(__BQL_\d+__|[\w.\-]+\.(?:txt|md)))$",
    re.IGNORECASE,
)

_FILE_WRITE_SAFE_RE = re.compile(
    r"^(?:(?:write)\s+(__BQL_\d+__)\s+(?:into|in|to)\s+(__BQL_\d+__|[\w.\-]+\.(?:txt|md))"
    r"|(__BQL_\d+__|[\w.\-]+\.(?:txt|md))\s+mein\s+(__BQL_\d+__)\s+(?:likho|write\s+karo|लिखो))$",
    re.IGNORECASE,
)
_FILE_READ_RE = re.compile(
    r"^read\s+(?:file\s+)?(__BQL_\d+__|[\w.\-/\\]+\.(?:txt|md|log|json|csv))\s+in\s+(\S+)$",
    re.IGNORECASE,
)


def _match_text_and_gui(cmd: NormalizedCommand, deps: dict[str, Any]) -> RuleMatchOutcome | None:
    text = cmd.masked_representation
    loc = detect_script_locale(text)
    aliases = deps["aliases"]

    # 1. Explicit Unicode GUI typing rules (preserves literal payload including command-like phrases)
    m_ge = _GUI_TYPE_EN_RE.match(text)
    if m_ge:
        literal_txt = restore_literal_argument(m_ge.group(1), cmd)
        raw_target = m_ge.group(2).strip()
        if not raw_target.lower().endswith((".txt", ".md")):
            app_res = aliases.resolve_application(raw_target)
            target_val = app_res.canonical_id if (app_res.resolved and app_res.canonical_id) else raw_target
            return RuleMatchOutcome(
                rule_id="text_gui_type",
                intent_id="desktop.text.type",
                locale=loc,
                tool_id="text.type",
                arguments={"target": target_val, "text": literal_txt},
                confidence_class=MatchConfidenceClass.STRONG_RULE_MATCH,
                evidence_reasons=("gui_typing_literal_preserved",),
            )

    m_gh = _GUI_TYPE_HI_RE.match(text)
    if m_gh:
        raw_target = m_gh.group(1).strip()
        literal_txt = restore_literal_argument(m_gh.group(2), cmd)
        if not raw_target.lower().endswith((".txt", ".md")):
            app_res = aliases.resolve_application(raw_target)
            target_val = app_res.canonical_id if (app_res.resolved and app_res.canonical_id) else raw_target
            return RuleMatchOutcome(
                rule_id="text_gui_type",
                intent_id="desktop.text.type",
                locale=loc,
                tool_id="text.type",
                arguments={"target": target_val, "text": literal_txt},
                confidence_class=MatchConfidenceClass.STRONG_RULE_MATCH,
                evidence_reasons=("gui_typing_literal_preserved",),
            )

    # 2. Explicit plain-text file append / initialize (generic 'write' NEVER becomes replace_content)
    m_app = _FILE_APPEND_RE.match(text)
    if m_app:
        if m_app.group(1) and m_app.group(2):
            rel = restore_literal_argument(m_app.group(1), cmd)
            val = restore_literal_argument(m_app.group(2), cmd)
        else:
            val = restore_literal_argument(m_app.group(3), cmd)
            rel = restore_literal_argument(m_app.group(4), cmd)
        return RuleMatchOutcome(
            rule_id="files_append_text",
            intent_id="filesystem.text.append",
            locale=loc,
            tool_id="files.append_text",
            arguments={"relative_path": rel, "text": val},
            confidence_class=MatchConfidenceClass.STRONG_RULE_MATCH,
            evidence_reasons=("append_literal_preserved",),
        )

    m_wr = _FILE_WRITE_SAFE_RE.match(text)
    if m_wr:
        if m_wr.group(1) and m_wr.group(2):
            val = restore_literal_argument(m_wr.group(1), cmd)
            rel = restore_literal_argument(m_wr.group(2), cmd)
        else:
            rel = restore_literal_argument(m_wr.group(3), cmd)
            val = restore_literal_argument(m_wr.group(4), cmd)
        return RuleMatchOutcome(
            rule_id="files_initialize_text",
            intent_id="filesystem.text.initialize",
            locale=loc,
            tool_id="files.initialize_text",
            arguments={"relative_path": rel, "text": val},
            confidence_class=MatchConfidenceClass.STRONG_RULE_MATCH,
            evidence_reasons=("safe_initialize_no_silent_overwrite",),
        )

    m_rd = _FILE_READ_RE.match(text)
    if m_rd:
        rel = restore_literal_argument(m_rd.group(1), cmd)
        root_val = aliases.resolve_root(m_rd.group(2)) or m_rd.group(2).strip().lower()
        return RuleMatchOutcome(
            rule_id="files_read_text",
            intent_id="filesystem.text.read",
            locale=loc,
            tool_id="files.read_text",
            arguments={"root": root_val, "relative_path": rel},
            confidence_class=MatchConfidenceClass.STRONG_RULE_MATCH,
            evidence_reasons=("read_text_matched",),
        )

    # 3. Delegate remaining Part 4.3 patterns to reviewed text_command_parser
    txt_res = parse_text_command(cmd.command_representation)
    if txt_res.matched:
        if txt_res.is_stop_request:
            return RuleMatchOutcome(
                rule_id="text_stop",
                intent_id="assistant.stop",
                locale=loc,
                tool_id="automation.stop",
                confidence_class=MatchConfidenceClass.EXACT,
            )
        if txt_res.is_compound:
            return RuleMatchOutcome(
                rule_id="text_compound",
                intent_id="filesystem.text.append",
                locale=loc,
                confidence_class=MatchConfidenceClass.NO_MATCH,
                error_code="COMPOUND_COMMAND_UNSUPPORTED",
                unsupported_reason=txt_res.reason or "Compound text editing request is not supported.",
            )
        if txt_res.missing_info_message:
            return RuleMatchOutcome(
                rule_id="text_clarify",
                intent_id="filesystem.text.append",
                locale=loc,
                clarification=build_clarification(
                    originating_request_id="",
                    missing_slots=("text",),
                    question=txt_res.missing_info_message,
                ),
                error_code="CLARIFICATION_REQUIRED",
            )
        intent_map = {
            "files.read_text": "filesystem.text.read",
            "files.create_text": "filesystem.text.create",
            "files.initialize_text": "filesystem.text.initialize",
            "files.append_text": "filesystem.text.append",
            "files.replace_text": "filesystem.text.replace_text",
            "files.replace_content": "filesystem.text.replace_content",
            "text.type": "desktop.text.type",
        }
        iid = intent_map.get(txt_res.command_id)
        if iid:
            return RuleMatchOutcome(
                rule_id=txt_res.command_id.replace(".", "_"),
                intent_id=iid,
                locale=loc,
                tool_id=txt_res.command_id,
                arguments=dict(txt_res.payload),
                confidence_class=MatchConfidenceClass.STRONG_RULE_MATCH,
                evidence_reasons=("text_command_parsed",),
            )

    return None


def register_text_rules(registry: RuleRegistry) -> None:
    for rid, iid, tid in (
        ("text_gui_type", "desktop.text.type", "text.type"),
        ("files_read_text", "filesystem.text.read", "files.read_text"),
        ("files_create_text", "filesystem.text.create", "files.create_text"),
        ("files_initialize_text", "filesystem.text.initialize", "files.initialize_text"),
        ("files_append_text", "filesystem.text.append", "files.append_text"),
        ("files_replace_text", "filesystem.text.replace_text", "files.replace_text"),
        ("files_replace_content", "filesystem.text.replace_content", "files.replace_content"),
    ):
        registry.register(
            RuleDefinition(
                rule_id=rid,
                intent_id=iid,
                locale="multilingual",
                pattern_summary=f"Safe text or GUI typing ({tid})",
                supported_aliases=(),
                target_tool_id=tid,
                required_slots=(),
                priority=850,
                specificity=88,
                matcher=_match_text_and_gui,
            )
        )
