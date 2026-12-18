"""Deterministic multilingual rules for browser navigation, search, media, and tabs."""

from __future__ import annotations

import re
from typing import Any

from jarvis_lite.brain.argument_parser import detect_script_locale
from jarvis_lite.brain.clarification import build_clarification
from jarvis_lite.brain.models import MatchConfidenceClass, NormalizedCommand
from jarvis_lite.brain.rule_registry import RuleDefinition, RuleMatchOutcome, RuleRegistry
from jarvis_lite.tools.browser_control.search.search_parser import parse_search_command

_URL_OR_SITE_OPEN_RE = re.compile(
    r"^(?:(?:open|navigate\s+to|go\s+to|visit)\s+((?:https?://\S+|[A-Za-z0-9\-]+\.[A-Za-z]{2,}\S*|google|youtube|github|wikipedia|gmail|stackoverflow))"
    r"|((?:https?://\S+|[A-Za-z0-9\-]+\.[A-Za-z]{2,}\S*|google|youtube|github|wikipedia|gmail|stackoverflow))\s+(?:kholo|khol\s+do|open\s+karo|खोलो))$",
    re.IGNORECASE,
)

_RESULT_SELECT_RE = re.compile(
    r"^(?:(?:open|play|select|watch|click)\s+(?:the\s+)?(first|1st|second|2nd|third|3rd|fourth|4th|fifth|5th)\s+(?:(?:video|search)\s+)?(video|result|link)"
    r"|(pehla|pehli|पहला|पहली|dusra|dusri|दूसरा|दूसरी|teesra|teesri|तीसरा|तीसरी|first|1st|second|2nd|third|3rd)\s+(video|result|वीडियो|रिजल्ट)\s+(chalao|play\s+karo|kholo|open\s+karo|चलाओ|खोलो))$",
    re.IGNORECASE,
)

_MEDIA_FULLSCREEN_RE = re.compile(
    r"^(?:enter\s+fullscreen|fullscreen\s+(?:the\s+)?video|video\s+fullscreen\s+karo|fullscreen\s+(?:karo|kar\s+do))$",
    re.IGNORECASE,
)

_MEDIA_DIRECT_RE = re.compile(
    r"^(?:(play|pause|resume)\s+(?:the\s+)?(?:browser\s+|active\s+)?video|video\s+(play\s+karo|pause\s+karo|resume\s+karo|chalao|roko))$",
    re.IGNORECASE,
)

_TAB_ORDINAL_RE = re.compile(
    r"^(?:(first|1st|second|2nd|third|3rd|fourth|4th|fifth|5th|pehla|dusra|doosra|teesra|पहला|दूसरा|तीसरा)\s+(?:browser\s+)?tab\s+(?:select\s+karo|par\s+jao|kholo|select|open)"
    r"|(?:select|switch\s+to)\s+(?:the\s+)?(?:browser\s+)?(?:tab\s+)?(first|1st|second|2nd|third|3rd|fourth|4th|fifth|5th)\s*(?:browser\s+)?(?:tab)?)$",
    re.IGNORECASE,
)

_MEDIA_PLAY_PAUSED_MAP = {
    "browser media play": ("browser.media.play", "browser.media_play"),
    "play browser video": ("browser.media.play", "browser.media_play"),
    "play active video": ("browser.media.play", "browser.media_play"),
    "browser media pause": ("browser.media.pause", "browser.media_pause"),
    "pause browser video": ("browser.media.pause", "browser.media_pause"),
    "pause active video": ("browser.media.pause", "browser.media_pause"),
    "browser media resume": ("browser.media.resume", "browser.media_resume"),
    "resume browser video": ("browser.media.resume", "browser.media_resume"),
    "resume active video": ("browser.media.resume", "browser.media_resume"),
    "browser media enter fullscreen": ("browser.media.fullscreen", "browser.media_enter_fullscreen"),
    "enter fullscreen": ("browser.media.fullscreen", "browser.media_enter_fullscreen"),
    "enter video fullscreen": ("browser.media.fullscreen", "browser.media_enter_fullscreen"),
    "browser media exit fullscreen": ("browser.media.exit_fullscreen", "browser.media_exit_fullscreen"),
    "exit fullscreen": ("browser.media.exit_fullscreen", "browser.media_exit_fullscreen"),
    "exit video fullscreen": ("browser.media.exit_fullscreen", "browser.media_exit_fullscreen"),
    "browser media status": ("browser.media.status", "browser.media_status"),
    "browser tabs list": ("browser.tab.list", "browser.tabs_list"),
    "list tabs": ("browser.tab.list", "browser.tabs_list"),
    "list browser tabs": ("browser.tab.list", "browser.tabs_list"),
    "browser tabs new": ("browser.tab.new", "browser.tabs_new"),
    "new tab": ("browser.tab.new", "browser.tabs_new"),
    "new browser tab": ("browser.tab.new", "browser.tabs_new"),
    "browser tabs next": ("browser.tab.next", "browser.tabs_next"),
    "next tab": ("browser.tab.next", "browser.tabs_next"),
    "next browser tab": ("browser.tab.next", "browser.tabs_next"),
    "browser tabs previous": ("browser.tab.previous", "browser.tabs_previous"),
    "previous tab": ("browser.tab.previous", "browser.tabs_previous"),
    "previous browser tab": ("browser.tab.previous", "browser.tabs_previous"),
    "browser tabs close": ("browser.tab.close", "browser.tabs_close"),
    "close tab": ("browser.tab.close", "browser.tabs_close"),
    "close browser tab": ("browser.tab.close", "browser.tabs_close"),
    "browser tabs select": ("browser.tab.select", "browser.tabs_select"),
    "select tab": ("browser.tab.select", "browser.tabs_select"),
    "select browser tab": ("browser.tab.select", "browser.tabs_select"),
    "browser back": ("browser.back", "browser.back"),
    "browser forward": ("browser.forward", "browser.forward"),
    "reload page": ("browser.reload", "browser.reload"),
    "browser reload": ("browser.reload", "browser.reload"),
}


def _match_browser_search(cmd: NormalizedCommand, deps: dict[str, Any]) -> RuleMatchOutcome | None:
    res = parse_search_command(cmd.command_representation)
    if not res.matched:
        return None
    loc = detect_script_locale(cmd.masked_representation)
    if res.is_negated or res.is_future_result_selection:
        return None
    if res.is_ambiguous_provider:
        return RuleMatchOutcome(
            rule_id="browser_search_ambiguous_provider",
            intent_id="browser.search.google",
            locale=loc,
            confidence_class=MatchConfidenceClass.AMBIGUOUS,
            clarification=build_clarification(
                originating_request_id="",
                missing_slots=("provider",),
                question="Sir, Google par search karna hai ya YouTube par?",
                permitted_candidates=("google", "youtube"),
            ),
            error_code="CLARIFICATION_REQUIRED",
        )
    if res.is_compound:
        return RuleMatchOutcome(
            rule_id="browser_search_compound",
            intent_id="browser.search.google",
            locale=loc,
            confidence_class=MatchConfidenceClass.NO_MATCH,
            error_code="COMPOUND_COMMAND_UNSUPPORTED",
            unsupported_reason=res.reason or "Compound browser search commands are not supported directly.",
        )
    if res.is_missing_query:
        return RuleMatchOutcome(
            rule_id="browser_search_missing_query",
            intent_id="browser.search.youtube" if res.provider_id == "youtube" else "browser.search.google",
            locale=loc,
            confidence_class=MatchConfidenceClass.INCOMPLETE_MATCH,
            clarification=build_clarification(
                originating_request_id="",
                missing_slots=("query",),
                question="Sir, kya search karna hai? Kripya search query batayein.",
            ),
            error_code="CLARIFICATION_REQUIRED",
        )
    if res.command_kind == "repeat_search":
        args = {"provider": res.provider_id} if res.provider_id else {}
        return RuleMatchOutcome(
            rule_id="browser_search_repeat",
            intent_id="browser.search.repeat",
            locale=loc,
            tool_id="browser.repeat_search",
            arguments=args,
            confidence_class=MatchConfidenceClass.STRONG_RULE_MATCH,
            evidence_reasons=("repeat_search_matched",),
        )
    if res.command_kind == "last_search":
        args = {"provider": res.provider_id} if res.provider_id else {}
        return RuleMatchOutcome(
            rule_id="browser_search_status",
            intent_id="browser.search.status",
            locale=loc,
            tool_id="browser.search_status",
            arguments=args,
            confidence_class=MatchConfidenceClass.STRONG_RULE_MATCH,
            evidence_reasons=("search_status_matched",),
        )
    if res.command_kind == "search" and res.query is not None:
        prov = res.provider_id or "google"
        intent_id = "browser.search.youtube" if prov == "youtube" else "browser.search.google"
        tool_id = "browser.search_youtube" if prov == "youtube" else "browser.search_google"
        args: dict[str, Any] = {"query": res.query}
        if res.browser_mode in {"managed", "default"}:
            args["browser_mode"] = res.browser_mode
        return RuleMatchOutcome(
            rule_id=f"browser_search_{prov}",
            intent_id=intent_id,
            locale=loc,
            tool_id=tool_id,
            arguments=args,
            confidence_class=MatchConfidenceClass.STRONG_RULE_MATCH,
            evidence_reasons=("search_query_literal_preserved", f"provider={prov}"),
        )
    return None


def _match_browser_result_or_media(cmd: NormalizedCommand, deps: dict[str, Any]) -> RuleMatchOutcome | None:
    text = cmd.masked_representation
    loc = detect_script_locale(text)
    nums = deps["numbers"]

    m_sel = _RESULT_SELECT_RE.match(text)
    if m_sel:
        ord_tok = m_sel.group(1) or m_sel.group(3)
        verb = (m_sel.group(5) or text.split()[0]).lower()
        idx = nums.parse_ordinal(ord_tok)
        if idx is None or idx < 1:
            return RuleMatchOutcome(
                rule_id="browser_play_result",
                intent_id="browser.media.play_result",
                locale=loc,
                tool_id="browser.play_result",
                confidence_class=MatchConfidenceClass.INCOMPLETE_MATCH,
                invalid_argument=True,
                error_code="INVALID_ARGUMENT",
                error_message="Result index must be a positive integer.",
            )
        if "chalao" in verb or "चलाओ" in verb or "play" in verb:
            tool_id = "browser.play_result"
        else:
            tool_id = "browser.open_video_result"
        intent_id = "browser.media.play_result" if tool_id == "browser.play_result" else "browser.result.open"
        return RuleMatchOutcome(
            rule_id="browser_play_result",
            intent_id=intent_id,
            locale=loc,
            tool_id=tool_id,
            arguments={"index": idx},
            confidence_class=MatchConfidenceClass.STRONG_RULE_MATCH,
            evidence_reasons=("ordinal_parsed", f"index={idx}"),
        )

    m_tab_ord = _TAB_ORDINAL_RE.match(text)
    if m_tab_ord:
        ord_tok = m_tab_ord.group(1) or m_tab_ord.group(2)
        idx = nums.parse_ordinal(ord_tok)
        if idx is not None and idx >= 1:
            return RuleMatchOutcome(
                rule_id="browser_tab_select",
                intent_id="browser.tab.select",
                locale=loc,
                tool_id="browser.tabs_select",
                arguments={"index": idx},
                confidence_class=MatchConfidenceClass.STRONG_RULE_MATCH,
                evidence_reasons=("tab_ordinal_parsed", f"index={idx}"),
            )

    if _MEDIA_FULLSCREEN_RE.match(text):
        return RuleMatchOutcome(
            rule_id="browser_media_enter_fullscreen",
            intent_id="browser.media.fullscreen",
            locale=loc,
            tool_id="browser.media_enter_fullscreen",
            arguments={},
            confidence_class=MatchConfidenceClass.STRONG_RULE_MATCH,
            evidence_reasons=("browser_fullscreen_matched",),
        )

    m_med = _MEDIA_DIRECT_RE.match(text)
    if m_med:
        verb = (m_med.group(1) or m_med.group(2) or "").lower()
        if "pause" in verb or "roko" in verb:
            iid, tid = "browser.media.pause", "browser.media_pause"
        elif "resume" in verb:
            iid, tid = "browser.media.resume", "browser.media_resume"
        else:
            iid, tid = "browser.media.play", "browser.media_play"
        return RuleMatchOutcome(
            rule_id=tid.replace(".", "_"),
            intent_id=iid,
            locale=loc,
            tool_id=tid,
            arguments={},
            confidence_class=MatchConfidenceClass.STRONG_RULE_MATCH,
            evidence_reasons=("browser_media_control_matched",),
        )

    from jarvis_lite.tools.browser_control.media_tab_parser import (
        parse_browser_media_or_tab_command,
    )

    parsed_mt = parse_browser_media_or_tab_command(cmd.original_text, cmd.command_representation)
    if parsed_mt is not None and parsed_mt.matched_phrase in _MEDIA_PLAY_PAUSED_MAP:
        intent_id, tool_id = _MEDIA_PLAY_PAUSED_MAP[parsed_mt.matched_phrase]
        args: dict[str, Any] = {}
        if tool_id == "browser.tabs_new" and parsed_mt.positional_args:
            args["target"] = " ".join(parsed_mt.positional_args)
        elif tool_id in {"browser.tabs_select", "browser.tabs_close"} and parsed_mt.positional_args:
            raw_sel = " ".join(parsed_mt.positional_args)
            maybe_idx = nums.parse_ordinal(raw_sel)
            if maybe_idx is not None:
                if maybe_idx < 1:
                    return RuleMatchOutcome(
                        rule_id=f"browser_{tool_id.split('.', 1)[1]}_invalid",
                        intent_id=intent_id,
                        locale=loc,
                        confidence_class=MatchConfidenceClass.INCOMPLETE_MATCH,
                        invalid_argument=True,
                        error_code="INVALID_ARGUMENT",
                        error_message="Tab index must be a positive integer >= 1.",
                    )
                args["index"] = maybe_idx
            else:
                args["title"] = raw_sel
        return RuleMatchOutcome(
            rule_id=f"browser_{tool_id.split('.', 1)[1]}",
            intent_id=intent_id,
            locale=loc,
            tool_id=tool_id,
            arguments=args,
            confidence_class=MatchConfidenceClass.STRONG_RULE_MATCH,
            evidence_reasons=("browser_media_or_tab_matched",),
        )

    m_url = _URL_OR_SITE_OPEN_RE.match(text)
    if m_url:
        tgt = (m_url.group(1) or m_url.group(2)).strip()
        return RuleMatchOutcome(
            rule_id="browser_open_url",
            intent_id="browser.open_url",
            locale=loc,
            tool_id="browser.open_url",
            arguments={"target": tgt},
            confidence_class=MatchConfidenceClass.STRONG_RULE_MATCH,
            evidence_reasons=("web_target_matched",),
        )

    return None


def register_browser_rules(registry: RuleRegistry) -> None:
    for rid, iid, tid in (
        ("browser_search_google", "browser.search.google", "browser.search_google"),
        ("browser_search_youtube", "browser.search.youtube", "browser.search_youtube"),
        ("browser_search_repeat", "browser.search.repeat", "browser.repeat_search"),
        ("browser_search_status", "browser.search.status", "browser.search_status"),
    ):
        registry.register(
            RuleDefinition(
                rule_id=rid,
                intent_id=iid,
                locale="multilingual",
                pattern_summary=f"Browser search rule ({tid})",
                supported_aliases=(),
                target_tool_id=tid,
                required_slots=("query",) if "search_" in rid else (),
                priority=850,
                specificity=90,
                matcher=_match_browser_search,
            )
        )
    for rid, iid, tid in (
        ("browser_play_result", "browser.media.play_result", "browser.play_result"),
        ("browser_open_url", "browser.open_url", "browser.open_url"),
        ("browser_tab_select", "browser.tab.select", "browser.tabs_select"),
    ):
        registry.register(
            RuleDefinition(
                rule_id=rid,
                intent_id=iid,
                locale="multilingual",
                pattern_summary=f"Browser interaction rule ({tid})",
                supported_aliases=(),
                target_tool_id=tid,
                required_slots=(),
                priority=780,
                specificity=82,
                matcher=_match_browser_result_or_media,
            )
        )
