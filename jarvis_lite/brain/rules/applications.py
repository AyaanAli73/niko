"""Deterministic English, Hindi, and Hinglish rules for Windows application management."""

from __future__ import annotations

import re
from typing import Any

from jarvis_lite.brain.aliases import AliasResolver
from jarvis_lite.brain.argument_parser import detect_script_locale
from jarvis_lite.brain.models import MatchConfidenceClass, NormalizedCommand
from jarvis_lite.brain.rule_registry import RuleDefinition, RuleMatchOutcome, RuleRegistry

_OPEN_PREFIX_RE = re.compile(r"^(?:open|launch|start)\s+(.+)$", re.IGNORECASE)
_OPEN_SUFFIX_RE = re.compile(
    r"^(.+?)\s+(?:open\s+kar\s+do|open\s+karo|open\s+kijiye|launch\s+karo|start\s+karo|chalu\s+karo|khol\s+do|kholo|kholna|खोल\s*दो|खोलो)$",
    re.IGNORECASE,
)
_APP_STATUS_RE = re.compile(
    r"^(?:is\s+(.+?)\s+running|(.+?)\s+installed\s+hai\s+kya|(.+?)\s+chal\s+raha\s+hai\s+kya|(.+?)\s+(?:app\s+)?status)$",
    re.IGNORECASE,
)
_APP_LIST_RE = re.compile(
    r"^(?:list\s+(?:installed\s+|supported\s+)?apps|show\s+(?:installed\s+|supported\s+)?applications|apps\s+dikhao)$",
    re.IGNORECASE,
)
_APP_INFO_RE = re.compile(r"^(?:app\s+info|info\s+about)\s+(.+)$", re.IGNORECASE)

_WEB_WORDS = frozenset({"google", "youtube", "github", "wikipedia", "gmail", "stackoverflow"})


def _looks_like_untrusted_path_or_exe(target: str) -> bool:
    low = target.strip().lower()
    if any(sep in low for sep in ("\\", "/", ":")):
        return True
    if low.endswith((".exe", ".bat", ".cmd", ".ps1", ".vbs", ".msi")):
        return True
    return False


def _match_apps_open(cmd: NormalizedCommand, deps: dict[str, Any]) -> RuleMatchOutcome | None:
    text = cmd.masked_representation
    # Never route quoted literal ambiguity or web URLs/files to app launcher
    if "__BQL_" in text:
        return None
    target: str | None = None
    m_pre = _OPEN_PREFIX_RE.match(text)
    if m_pre:
        target = m_pre.group(1).strip()
        locale = "en"
    else:
        m_suf = _OPEN_SUFFIX_RE.match(text)
        if m_suf:
            target = m_suf.group(1).strip()
            locale = detect_script_locale(text)
        else:
            return None

    if not target:
        return None
    low = target.lower()

    # Never hijack web URLs/domains (including https://...) as filesystem app paths
    if low in _WEB_WORDS or "://" in low or low.endswith(" normally") or low.startswith(("http://", "https://")):
        return None

    if _looks_like_untrusted_path_or_exe(target):
        return RuleMatchOutcome(
            rule_id="app_open_reject_unsafe",
            intent_id="application.open",
            locale=locale,
            tool_id="apps.open",
            confidence_class=MatchConfidenceClass.INCOMPLETE_MATCH,
            invalid_argument=True,
            error_code="UNSAFE_APPLICATION_TARGET",
            error_message="Direct executable paths or arbitrary binaries cannot be launched as application aliases.",
        )

    aliases: AliasResolver = deps["aliases"]
    res = aliases.resolve_application(target)
    if res.resolved and res.canonical_id:
        rule_id = "app_open_en" if locale == "en" else ("app_open_hi" if locale == "hi" else "app_open_hinglish")
        return RuleMatchOutcome(
            rule_id=rule_id,
            intent_id="application.open",
            locale=locale,
            tool_id="apps.open",
            arguments={"alias": res.canonical_id},
            confidence_class=MatchConfidenceClass.STRONG_RULE_MATCH,
            evidence_reasons=("verb_matched:OPEN", f"alias_resolved:{res.canonical_id}"),
        )

    # Let browser / file / workflow / document rules claim non-app targets cleanly
    if low in _WEB_WORDS or "." in low or "://" in low:
        return None
    if any(
        kw in low
        for kw in (
            "tab", "pdf", "file", "folder", "document", "workspace", "project",
            "that", "this", "thing", "something", "woh", "cheez", "usko", "isko",
            "first", "second", "third", "pehla", "pehli", "dusra", "dusri",
            "पहला", "पहली", "दूसरा", "फाइल", "टैब", "वर्कस्पेस",
        )
    ):
        return None

    # Reject unknown application alias cleanly without guessing or launching arbitrary programs
    return RuleMatchOutcome(
        rule_id="app_open_unknown_alias",
        intent_id="application.open",
        locale=locale,
        tool_id="apps.open",
        confidence_class=MatchConfidenceClass.INCOMPLETE_MATCH,
        invalid_argument=True,
        error_code="INVALID_APPLICATION",
        error_message=f"'{target}' is not in the approved JARVIS Lite application registry.",
    )


def _match_apps_status(cmd: NormalizedCommand, deps: dict[str, Any]) -> RuleMatchOutcome | None:
    text = cmd.masked_representation
    m = _APP_STATUS_RE.match(text)
    if not m:
        return None
    target = next((g for g in m.groups() if g), "").strip()
    if not target or target.lower() in {"system", "jarvis", "browser", "video", "file", "workflow", "network"}:
        return None
    aliases: AliasResolver = deps["aliases"]
    res = aliases.resolve_application(target)
    if not res.resolved or not res.canonical_id:
        return None
    return RuleMatchOutcome(
        rule_id="app_status_check",
        intent_id="application.status",
        locale=detect_script_locale(text),
        tool_id="apps.status",
        arguments={"alias": res.canonical_id},
        confidence_class=MatchConfidenceClass.STRONG_RULE_MATCH,
        evidence_reasons=("status_query_matched", f"alias_resolved:{res.canonical_id}"),
    )


def _match_apps_list(cmd: NormalizedCommand, _deps: dict[str, Any]) -> RuleMatchOutcome | None:
    if _APP_LIST_RE.match(cmd.masked_representation):
        avail = "installed" in cmd.masked_representation.lower()
        return RuleMatchOutcome(
            rule_id="app_list",
            intent_id="application.list",
            locale=detect_script_locale(cmd.masked_representation),
            tool_id="apps.list",
            arguments={"available_only": avail},
            confidence_class=MatchConfidenceClass.EXACT,
            evidence_reasons=("app_list_matched",),
        )
    return None


def _match_apps_info(cmd: NormalizedCommand, deps: dict[str, Any]) -> RuleMatchOutcome | None:
    m = _APP_INFO_RE.match(cmd.masked_representation)
    if not m:
        return None
    res = deps["aliases"].resolve_application(m.group(1).strip())
    if not res.resolved or not res.canonical_id:
        return None
    return RuleMatchOutcome(
        rule_id="app_info",
        intent_id="application.info",
        locale="en",
        tool_id="apps.info",
        arguments={"alias": res.canonical_id},
        confidence_class=MatchConfidenceClass.STRONG_RULE_MATCH,
        evidence_reasons=("app_info_matched",),
    )


def register_application_rules(registry: RuleRegistry) -> None:
    for rid in ("app_open_en", "app_open_hinglish", "app_open_hi"):
        registry.register(
            RuleDefinition(
                rule_id=rid,
                intent_id="application.open",
                locale=rid.rsplit("_", 1)[-1],
                pattern_summary="Launch approved Windows application via verified alias",
                supported_aliases=("open <app>", "<app> kholo", "<app> खोलो", "browser khol do"),
                target_tool_id="apps.open",
                required_slots=("alias",),
                priority=700,
                specificity=70,
                matcher=_match_apps_open,
            )
        )
    registry.register(
        RuleDefinition(
            rule_id="app_status_check",
            intent_id="application.status",
            locale="multilingual",
            pattern_summary="Check application installation or running status",
            supported_aliases=("is <app> running", "<app> status"),
            target_tool_id="apps.status",
            required_slots=("alias",),
            priority=750,
            specificity=75,
            matcher=_match_apps_status,
        )
    )
    registry.register(
        RuleDefinition(
            rule_id="app_list",
            intent_id="application.list",
            locale="multilingual",
            pattern_summary="List registered or installed applications",
            supported_aliases=("list apps", "apps dikhao"),
            target_tool_id="apps.list",
            required_slots=(),
            priority=760,
            specificity=80,
            matcher=_match_apps_list,
        )
    )
    registry.register(
        RuleDefinition(
            rule_id="app_info",
            intent_id="application.info",
            locale="en",
            pattern_summary="Show application registry details",
            supported_aliases=("app info <app>",),
            target_tool_id="apps.info",
            required_slots=("alias",),
            priority=755,
            specificity=78,
            matcher=_match_apps_info,
        )
    )
