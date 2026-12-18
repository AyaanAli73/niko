"""Deterministic multilingual rules for Windows Core Audio and display brightness."""

from __future__ import annotations

import re
from typing import Any

from jarvis_lite.brain.argument_parser import detect_script_locale
from jarvis_lite.brain.models import MatchConfidenceClass, NormalizedCommand
from jarvis_lite.brain.number_parser import NumericArgumentParser
from jarvis_lite.brain.rule_registry import RuleDefinition, RuleMatchOutcome, RuleRegistry

_AUDIO_TARGET = r"(?:(?:system\s+|master\s+)?(?:volume|sound|audio|awaaz|आवाज़|वॉल्यूम))"
_PCT_UNIT = r"(?:\s*%|\s*percent|\s*pratishat|\s*प्रतिशत)?"

_VOL_SET_EN_RE = re.compile(
    rf"^(?:set\s+)?{_AUDIO_TARGET}\s+(?:to\s+)?(.+?){_PCT_UNIT}$",
    re.IGNORECASE,
)
_VOL_SET_HI_RE = re.compile(
    rf"^{_AUDIO_TARGET}\s+(.+?){_PCT_UNIT}\s+(?:set\s+karo|kar\s+do|karo|कर\s+दो|करो|सेट\s+करो)$",
    re.IGNORECASE,
)
_VOL_REL_RE = re.compile(
    rf"^(?:(?:increase|raise|turn\s+up)\s+{_AUDIO_TARGET}(?:\s+by)?(?:\s+(.+))?"
    rf"|(?:decrease|lower|turn\s+down|reduce)\s+{_AUDIO_TARGET}(?:\s+by)?(?:\s+(.+))?"
    rf"|{_AUDIO_TARGET}\s+(?:thoda\s+|thodi\s+)?(?:(.+?){_PCT_UNIT}\s+)?(badhao|बढ़ाओ|ghatao|kam\s+kar\s+do|kam\s+karo|कम\s*करो|घटाओ))$",
    re.IGNORECASE,
)

_VOL_GET_RE = re.compile(
    r"^(?:get\s+volume|what\s+is\s+(?:the\s+)?volume|current\s+volume|volume\s+kitna\s+hai|awaaz\s+kitni\s+hai|आवाज़\s+कितनी\s+है)$",
    re.IGNORECASE,
)
_MUTE_RE = re.compile(
    r"^(?:mute(?:\s+(?:audio|sound|volume|system))?|mute\s+kar\s+do|mute\s+karo|awaaz\s+band\s+karo|आवाज़\s+बंद\s+करो)$",
    re.IGNORECASE,
)
_UNMUTE_RE = re.compile(
    r"^(?:unmute(?:\s+(?:audio|sound|volume|system))?|unmute\s+kar\s+do|unmute\s+karo|awaaz\s+chalu\s+karo|आवाज़\s+चालू\s+करो)$",
    re.IGNORECASE,
)
_MUTE_GET_RE = re.compile(r"^(?:mute\s+status|is\s+(?:audio|sound)\s+muted)$", re.IGNORECASE)

_BRIGHT_SET_RE = re.compile(
    r"^(?:(?:set\s+)?(?:screen\s+|display\s+)?(?:brightness|ब्राइटनेस)\s+(?:to\s+)?(.+?)(?:\s*%|\s*percent|\s*pratishat|\s*प्रतिशत)?(?:\s+(?:set\s+karo|kar\s+do|karo|करो))?)$",
    re.IGNORECASE,
)
_BRIGHT_GET_RE = re.compile(
    r"^(?:get\s+brightness|brightness\s+kitni\s+hai|current\s+brightness)$",
    re.IGNORECASE,
)

_SET_STOPWORDS = {"set", "to", "set karo", "kar do", "karo", "कर दो", "करो", "सेट करो", "high", "low"}


def _match_audio_query_or_mute(cmd: NormalizedCommand, _deps: dict[str, Any]) -> RuleMatchOutcome | None:
    text = cmd.masked_representation
    loc = detect_script_locale(text)
    if _VOL_GET_RE.match(text):
        return RuleMatchOutcome(
            rule_id="audio_get_volume",
            intent_id="audio.volume.get",
            locale=loc,
            tool_id="audio.get_volume",
            confidence_class=MatchConfidenceClass.EXACT,
            evidence_reasons=("audio_query_matched",),
        )
    if _MUTE_RE.match(text):
        return RuleMatchOutcome(
            rule_id="audio_mute",
            intent_id="audio.mute",
            locale=loc,
            tool_id="audio.mute",
            confidence_class=MatchConfidenceClass.EXACT,
            evidence_reasons=("audio_mute_matched",),
        )
    if _UNMUTE_RE.match(text):
        return RuleMatchOutcome(
            rule_id="audio_unmute",
            intent_id="audio.unmute",
            locale=loc,
            tool_id="audio.unmute",
            confidence_class=MatchConfidenceClass.EXACT,
            evidence_reasons=("audio_unmute_matched",),
        )
    if _MUTE_GET_RE.match(text):
        return RuleMatchOutcome(
            rule_id="audio_get_mute",
            intent_id="audio.mute.get",
            locale=loc,
            tool_id="audio.get_mute",
            confidence_class=MatchConfidenceClass.EXACT,
            evidence_reasons=("audio_mute_status_matched",),
        )
    return None


def _match_audio_relative(cmd: NormalizedCommand, deps: dict[str, Any]) -> RuleMatchOutcome | None:
    text = cmd.masked_representation
    m = _VOL_REL_RE.match(text)
    if not m:
        return None
    loc = detect_script_locale(text)
    num_parser: NumericArgumentParser = deps["numbers"]

    raw_step: str | None = None
    is_inc = True
    if m.group(1) is not None or text.lower().startswith(("increase", "raise", "turn up")):
        raw_step = m.group(1)
        is_inc = True
    elif m.group(2) is not None or text.lower().startswith(("decrease", "lower", "turn down", "reduce")):
        raw_step = m.group(2)
        is_inc = False
    elif m.group(4):
        raw_step = m.group(3)
        verb = m.group(4).lower()
        is_inc = ("badhao" in verb) or ("बढ़ाओ" in verb)

    intent_id = "audio.volume.increase" if is_inc else "audio.volume.decrease"
    tool_id = "audio.increase_volume" if is_inc else "audio.decrease_volume"
    rule_id = "audio_volume_increase" if is_inc else "audio_volume_decrease"

    if raw_step and raw_step.strip():
        parsed = num_parser.parse_number(raw_step.strip(), min_value=1, max_value=50)
        if not parsed.valid:
            return RuleMatchOutcome(
                rule_id=rule_id,
                intent_id=intent_id,
                locale=loc,
                tool_id=tool_id,
                confidence_class=MatchConfidenceClass.INCOMPLETE_MATCH,
                invalid_argument=True,
                error_code=parsed.error_code or "INVALID_ARGUMENT",
                error_message=parsed.reason or "Volume adjustment step must be between 1 and 50.",
            )
        return RuleMatchOutcome(
            rule_id=rule_id,
            intent_id=intent_id,
            locale=loc,
            tool_id=tool_id,
            arguments={"step": parsed.value},
            confidence_class=MatchConfidenceClass.STRONG_RULE_MATCH,
            evidence_reasons=("relative_volume_matched", f"step={parsed.value}"),
        )

    return RuleMatchOutcome(
        rule_id=rule_id,
        intent_id=intent_id,
        locale=loc,
        tool_id=tool_id,
        arguments={},
        confidence_class=MatchConfidenceClass.STRONG_RULE_MATCH,
        evidence_reasons=("relative_volume_default_step",),
    )


def _match_audio_set(cmd: NormalizedCommand, deps: dict[str, Any]) -> RuleMatchOutcome | None:
    text = cmd.masked_representation
    loc = detect_script_locale(text)
    if _VOL_REL_RE.match(text):
        return None
    m_hi = _VOL_SET_HI_RE.match(text)
    m_en = _VOL_SET_EN_RE.match(text) if not m_hi else None
    raw_val = m_hi.group(1).strip() if m_hi else (m_en.group(1).strip() if m_en else None)
    if not raw_val or raw_val.lower() in _SET_STOPWORDS or "kitn" in raw_val.lower() or "कितन" in raw_val:
        return None
    if any(k in raw_val.lower() for k in ("badhao", "ghatao", "kam", "बढ़ाओ", "घटाओ", "कम")):
        return None

    num_parser: NumericArgumentParser = deps["numbers"]
    parsed = num_parser.parse_number(raw_val, min_value=0, max_value=100)
    if not parsed.valid:
        return RuleMatchOutcome(
            rule_id="audio_set_volume",
            intent_id="audio.volume.set",
            locale=loc,
            tool_id="audio.set_volume",
            confidence_class=MatchConfidenceClass.INCOMPLETE_MATCH,
            invalid_argument=True,
            error_code=parsed.error_code or "INVALID_ARGUMENT",
            error_message=parsed.reason or "Volume percentage must be a finite number between 0 and 100.",
        )

    return RuleMatchOutcome(
        rule_id="audio_set_volume",
        intent_id="audio.volume.set",
        locale=loc,
        tool_id="audio.set_volume",
        arguments={"percent": parsed.value},
        confidence_class=MatchConfidenceClass.STRONG_RULE_MATCH,
        evidence_reasons=("absolute_volume_matched", f"percent={parsed.value}"),
    )


def _match_brightness(cmd: NormalizedCommand, deps: dict[str, Any]) -> RuleMatchOutcome | None:
    text = cmd.masked_representation
    loc = detect_script_locale(text)
    if _BRIGHT_GET_RE.match(text):
        return RuleMatchOutcome(
            rule_id="display_get_brightness",
            intent_id="display.brightness.get",
            locale=loc,
            tool_id="display.get_brightness",
            confidence_class=MatchConfidenceClass.EXACT,
            evidence_reasons=("brightness_query_matched",),
        )
    m = _BRIGHT_SET_RE.match(text)
    if not m:
        return None
    raw_val = m.group(1).strip()
    if not raw_val or "kitn" in raw_val.lower() or raw_val.lower() in _SET_STOPWORDS:
        return None
    parsed = deps["numbers"].parse_number(raw_val, min_value=10, max_value=100)
    if not parsed.valid:
        return RuleMatchOutcome(
            rule_id="display_set_brightness",
            intent_id="display.brightness.set",
            locale=loc,
            tool_id="display.set_brightness",
            confidence_class=MatchConfidenceClass.INCOMPLETE_MATCH,
            invalid_argument=True,
            error_code=parsed.error_code or "INVALID_ARGUMENT",
            error_message=parsed.reason or "Brightness percentage must be between 10 and 100.",
        )
    return RuleMatchOutcome(
        rule_id="display_set_brightness",
        intent_id="display.brightness.set",
        locale=loc,
        tool_id="display.set_brightness",
        arguments={"percent": parsed.value},
        confidence_class=MatchConfidenceClass.STRONG_RULE_MATCH,
        evidence_reasons=("display_brightness_matched", f"percent={parsed.value}"),
    )


def register_audio_rules(registry: RuleRegistry) -> None:
    for rid, iid, tid in (
        ("audio_get_volume", "audio.volume.get", "audio.get_volume"),
        ("audio_mute", "audio.mute", "audio.mute"),
        ("audio_unmute", "audio.unmute", "audio.unmute"),
        ("audio_get_mute", "audio.mute.get", "audio.get_mute"),
    ):
        registry.register(
            RuleDefinition(
                rule_id=rid,
                intent_id=iid,
                locale="multilingual",
                pattern_summary=f"System audio control ({tid})",
                supported_aliases=(),
                target_tool_id=tid,
                required_slots=(),
                priority=820,
                specificity=85,
                matcher=_match_audio_query_or_mute,
            )
        )
    for rid, iid, tid in (
        ("audio_volume_increase", "audio.volume.increase", "audio.increase_volume"),
        ("audio_volume_decrease", "audio.volume.decrease", "audio.decrease_volume"),
    ):
        registry.register(
            RuleDefinition(
                rule_id=rid,
                intent_id=iid,
                locale="multilingual",
                pattern_summary=f"Relative volume adjustment ({tid})",
                supported_aliases=("volume badhao", "sound 5 kam karo"),
                target_tool_id=tid,
                required_slots=(),
                priority=815,
                specificity=82,
                matcher=_match_audio_relative,
            )
        )
    registry.register(
        RuleDefinition(
            rule_id="audio_set_volume",
            intent_id="audio.volume.set",
            locale="multilingual",
            pattern_summary="Absolute volume level 0..100 (EN/HI/Hinglish digits and words)",
            supported_aliases=("volume 40 kar do", "set volume to 40", "awaaz chalis kar do", "आवाज़ ४० प्रतिशत कर दो"),
            target_tool_id="audio.set_volume",
            required_slots=("percent",),
            priority=810,
            specificity=80,
            matcher=_match_audio_set,
        )
    )
    for rid, iid, tid, req in (
        ("display_get_brightness", "display.brightness.get", "display.get_brightness", ()),
        ("display_set_brightness", "display.brightness.set", "display.set_brightness", ("percent",)),
    ):
        registry.register(
            RuleDefinition(
                rule_id=rid,
                intent_id=iid,
                locale="multilingual",
                pattern_summary=f"Display brightness rule ({tid})",
                supported_aliases=(),
                target_tool_id=tid,
                required_slots=req,
                priority=805,
                specificity=80,
                matcher=_match_brightness,
            )
        )
