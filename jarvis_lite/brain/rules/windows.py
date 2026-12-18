"""Deterministic multilingual rules for verified Windows window management."""

from __future__ import annotations

import re
from typing import Any

from jarvis_lite.brain.argument_parser import detect_script_locale
from jarvis_lite.brain.models import MatchConfidenceClass, NormalizedCommand
from jarvis_lite.brain.rule_registry import RuleDefinition, RuleMatchOutcome, RuleRegistry

_LIST_WINDOWS_RE = re.compile(
    r"^(?:list\s+(?:open\s+)?windows|show\s+(?:open\s+)?windows|khule\s+windows\s+dikhao|kaunse\s+windows\s+khule\s+hain)$",
    re.IGNORECASE,
)
_ACTIVE_WINDOW_RE = re.compile(
    r"^(?:active\s+window|current\s+window|kaunsi\s+window\s+active\s+hai)$",
    re.IGNORECASE,
)

_EN_WINDOW_RE = re.compile(
    r"^(focus|minimize|maximize|restore|close)\s+(?:the\s+)?(.+?)(?:\s+window)?$",
    re.IGNORECASE,
)
_HI_WINDOW_RE = re.compile(
    r"^(.+?)\s+(?:window\s+)?(?:(par\s+(?:focus|switch)\s+karo|saamne\s+lao|सामने\s+लाओ)"
    r"|(minimize\s+karo|minimize\s+kar\s+do|chhota\s+karo|मिनिमाइज़\s+करो)"
    r"|(maximize\s+karo|bada\s+kar\s+do|मैक्सिमाइज़\s+करो)"
    r"|(restore\s+karo|normal\s+size\s+karo|normal\s+karo)"
    r"|(band\s+karo|close\s+kar\s+do|band\s+kar\s+do|बंद\s+करो))$",
    re.IGNORECASE,
)
_SNAP_RE = re.compile(
    r"^(?:snap\s+(.+?)\s+(left|right|center)|(.+?)\s+(left|right)\s+(?:half|side)\s+mein\s+rakho|center\s+(.+))$",
    re.IGNORECASE,
)
_MOVE_MON_RE = re.compile(
    r"^(?:move\s+(.+?)\s+to\s+monitor\s+(\S+)|(.+?)\s+(?:second|2nd)\s+monitor\s+par\s+le\s+jao)$",
    re.IGNORECASE,
)

_NON_WINDOW_TARGETS = frozenset(
    {
        "tab", "current tab", "browser tab", "that", "this", "it", "something",
        "that app", "this app", "that window", "this window", "that app window", "this app window",
        "is", "is window", "us", "us window", "woh", "woh window", "usko", "isko",
        "computer", "pc", "system", "volume", "sound", "awaaz", "video", "browser",
        "file", "folder", "fullscreen",
    }
)


def _resolve_win_target(raw_target: str, deps: dict[str, Any]) -> str | None:
    cleaned = raw_target.strip()
    low = cleaned.lower()
    if not low or low in _NON_WINDOW_TARGETS:
        return None
    if low.startswith(("that ", "this ", "is ", "us ", "woh ", "which ")):
        return None
    # Reject raw numeric HWND handles supplied via natural language text
    if low.isdigit() or re.match(r"^(?:hwnd|handle)\s*:?\s*\d+$", low):
        return None
    res = deps["aliases"].resolve_application(cleaned)
    return res.canonical_id if (res.resolved and res.canonical_id) else cleaned


def _match_window_list(cmd: NormalizedCommand, _deps: dict[str, Any]) -> RuleMatchOutcome | None:
    text = cmd.masked_representation
    if _LIST_WINDOWS_RE.match(text):
        return RuleMatchOutcome(
            rule_id="window_list",
            intent_id="window.list",
            locale=detect_script_locale(text),
            tool_id="windows.list",
            arguments={},
            confidence_class=MatchConfidenceClass.EXACT,
            evidence_reasons=("window_list_matched",),
        )
    if _ACTIVE_WINDOW_RE.match(text):
        return RuleMatchOutcome(
            rule_id="window_active",
            intent_id="window.active",
            locale=detect_script_locale(text),
            tool_id="windows.active",
            arguments={},
            confidence_class=MatchConfidenceClass.EXACT,
            evidence_reasons=("window_active_matched",),
        )
    return None


def _match_window_action(cmd: NormalizedCommand, deps: dict[str, Any]) -> RuleMatchOutcome | None:
    text = cmd.masked_representation
    if "__BQL_" in text:
        return None

    m_snap = _SNAP_RE.match(text)
    if m_snap:
        if m_snap.group(1):
            raw_t, preset = m_snap.group(1), m_snap.group(2).upper()
        elif m_snap.group(3):
            raw_t, preset = m_snap.group(3), m_snap.group(4).upper()
        else:
            raw_t, preset = m_snap.group(5), "CENTER"
        preset_norm = {"LEFT": "LEFT_HALF", "RIGHT": "RIGHT_HALF", "CENTER": "CENTER"}[preset]
        tgt = _resolve_win_target(raw_t, deps)
        if not tgt:
            return None
        return RuleMatchOutcome(
            rule_id="window_place",
            intent_id="window.place",
            locale=detect_script_locale(text),
            tool_id="windows.place",
            arguments={"window_id": tgt, "preset": preset_norm},
            confidence_class=MatchConfidenceClass.STRONG_RULE_MATCH,
            evidence_reasons=("window_place_matched",),
        )

    m_mon = _MOVE_MON_RE.match(text)
    if m_mon:
        raw_t = m_mon.group(1) or m_mon.group(3)
        mon = m_mon.group(2) or "2"
        tgt = _resolve_win_target(raw_t, deps)
        if not tgt:
            return None
        return RuleMatchOutcome(
            rule_id="window_move_monitor",
            intent_id="window.move_to_monitor",
            locale=detect_script_locale(text),
            tool_id="windows.move_to_monitor",
            arguments={"window_id": tgt, "monitor": mon},
            confidence_class=MatchConfidenceClass.STRONG_RULE_MATCH,
            evidence_reasons=("window_move_monitor_matched",),
        )

    action: str | None = None
    raw_target: str | None = None
    m_en = _EN_WINDOW_RE.match(text)
    if m_en:
        action = m_en.group(1).lower()
        raw_target = m_en.group(2).strip()
    else:
        m_hi = _HI_WINDOW_RE.match(text)
        if m_hi:
            raw_target = m_hi.group(1).strip()
            if m_hi.group(2):
                action = "focus"
            elif m_hi.group(3):
                action = "minimize"
            elif m_hi.group(4):
                action = "maximize"
            elif m_hi.group(5):
                action = "restore"
            elif m_hi.group(6):
                action = "close"

    if not action or not raw_target:
        return None
    tgt = _resolve_win_target(raw_target, deps)
    if not tgt:
        return None
    # Verify target resolves either to known app OR explicit 'window' phrasing was used
    aliases = deps["aliases"]
    if not aliases.resolve_application(raw_target).resolved and "window" not in text.lower():
        return None

    intent_map = {
        "focus": ("window.focus", "windows.focus", "window_focus"),
        "minimize": ("window.minimize", "windows.minimize", "window_minimize"),
        "maximize": ("window.maximize", "windows.maximize", "window_maximize"),
        "restore": ("window.restore", "windows.restore", "window_restore"),
        "close": ("window.close", "windows.close", "window_close"),
    }
    intent_id, tool_id, rule_id = intent_map[action]
    return RuleMatchOutcome(
        rule_id=rule_id,
        intent_id=intent_id,
        locale=detect_script_locale(text),
        tool_id=tool_id,
        arguments={"window_id": tgt},
        confidence_class=MatchConfidenceClass.STRONG_RULE_MATCH,
        evidence_reasons=(f"verb_matched:{action.upper()}", f"target:{tgt}"),
    )


def register_window_rules(registry: RuleRegistry) -> None:
    registry.register(
        RuleDefinition(
            rule_id="window_list",
            intent_id="window.list",
            locale="multilingual",
            pattern_summary="List open Windows desktop windows",
            supported_aliases=("list windows", "khule windows dikhao"),
            target_tool_id="windows.list",
            required_slots=(),
            priority=740,
            specificity=80,
            matcher=_match_window_list,
        )
    )
    registry.register(
        RuleDefinition(
            rule_id="window_active",
            intent_id="window.active",
            locale="multilingual",
            pattern_summary="Inspect current foreground window",
            supported_aliases=("active window",),
            target_tool_id="windows.active",
            required_slots=(),
            priority=740,
            specificity=80,
            matcher=_match_window_list,
        )
    )
    for rid, iid, tid in (
        ("window_focus", "window.focus", "windows.focus"),
        ("window_minimize", "window.minimize", "windows.minimize"),
        ("window_maximize", "window.maximize", "windows.maximize"),
        ("window_restore", "window.restore", "windows.restore"),
        ("window_close", "window.close", "windows.close"),
        ("window_place", "window.place", "windows.place"),
        ("window_move_monitor", "window.move_to_monitor", "windows.move_to_monitor"),
    ):
        registry.register(
            RuleDefinition(
                rule_id=rid,
                intent_id=iid,
                locale="multilingual",
                pattern_summary=f"Window action rule ({tid})",
                supported_aliases=(),
                target_tool_id=tid,
                required_slots=("window_id",),
                priority=730,
                specificity=75,
                matcher=_match_window_action,
            )
        )
