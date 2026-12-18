"""Deterministic multilingual fast-path rules for Phase 06 Part 6.1 voice capture commands."""

from __future__ import annotations

import re
from typing import Any

from jarvis_lite.brain.argument_parser import detect_script_locale
from jarvis_lite.brain.models import MatchConfidenceClass, NormalizedCommand
from jarvis_lite.brain.rule_registry import RuleDefinition, RuleMatchOutcome, RuleRegistry

_LIST_MICS_RE = re.compile(
    r"^(?:list\s+(?:all\s+)?(?:microphones?|mics?)|show\s+(?:all\s+)?(?:microphones?|mics?)|"
    r"(?:microphone|mic)\s+devices?\s+(?:dikhao|batao|list\s+karo)|माइक्रोफोन\s+(?:दिखाओ|बताओ))$",
    re.IGNORECASE,
)

_MIC_STATUS_RE = re.compile(
    r"^(?:(?:voice(?:\s+capture)?|mic(?:rophone)?)\s+status|"
    r"(?:current|active)\s+(?:mic(?:rophone)?)(?:\s+(?:batao|kya\s+hai))?|"
    r"वर्तमान\s+माइक्रोफोन\s+बताओ)$",
    re.IGNORECASE,
)

_SELECT_MIC_RE = re.compile(
    r"^(?:(?:select|use|choose)\s+(?:mic(?:rophone)?)\s+(.+?)|(?:mic(?:rophone)?)\s+(.+?)\s+(?:select\s+karo|chuno|चुनें|चुनो))$",
    re.IGNORECASE,
)

_DEFAULT_MIC_RE = re.compile(
    r"^(?:(?:use|reset(?:\s+to)?)\s+default\s+(?:mic(?:rophone)?)|default\s+(?:mic(?:rophone)?)\s+(?:use\s+karo|set\s+karo))$",
    re.IGNORECASE,
)

_TEST_MIC_RE = re.compile(
    r"^(?:test\s+(?:mic(?:rophone)?)|(?:mic(?:rophone)?)\s+test(?:\s+karo)?)$",
    re.IGNORECASE,
)

_CANCEL_REC_RE = re.compile(
    r"^(?:cancel\s+recording|abort\s+recording|recording\s+(?:cancel|band)\s+karo)$",
    re.IGNORECASE,
)

_DISCARD_REC_RE = re.compile(
    r"^(?:discard\s+recording|clear\s+recording|recording\s+discard\s+karo)$",
    re.IGNORECASE,
)

_VAD_STATUS_RE = re.compile(
    r"^(?:(?:voice\s+)?vad\s+status|noise\s+floor\s+status)$",
    re.IGNORECASE,
)

_CALIBRATE_NOISE_RE = re.compile(
    r"^(?:calibrate\s+(?:mic(?:rophone)?|noise)|quiet\s+room\s+calibration)$",
    re.IGNORECASE,
)

_STT_STATUS_RE = re.compile(
    r"^(?:(?:voice\s+)?stt\s+status|speech\s+recognition\s+status|whisper\s+status)$",
    re.IGNORECASE,
)

_TRANSCRIBE_RE = re.compile(
    r"^(?:transcribe(?:\s+(?:audio|capture|recording))?|voice\s+transcribe)$",
    re.IGNORECASE,
)

_NORM_STATUS_RE = re.compile(
    r"^(?:(?:voice|hinglish)\s+)?normalizer\s+status$",
    re.IGNORECASE,
)

_ROUTE_STATUS_RE = re.compile(
    r"^voice\s+(?:routing|execution)\s+status$",
    re.IGNORECASE,
)

_PROVIDER_STATUS_RE = re.compile(
    r"^(?:(?:speech|voice)\s+provider\s+status(?:\s+batao)?|stt\s+providers?)$",
    re.IGNORECASE,
)

_SELECT_PROVIDER_RE = re.compile(
    r"^(?:speech\s+provider|select\s+provider|use\s+provider)\s+(whisper|whisper_cpp|vosk\s+hindi|vosk_hi|vosk\s+english|vosk_en_us|vosk_en_in)$",
    re.IGNORECASE,
)

_WAKE_STATUS_RE = re.compile(
    r"^(?:voice\s+mode\s+status|wake\s*word\s+status)$",
    re.IGNORECASE,
)

_ENABLE_WAKE_RE = re.compile(
    r"^(?:enable\s+wake\s*word|wake\s*word\s+on)$",
    re.IGNORECASE,
)

_DISABLE_WAKE_RE = re.compile(
    r"^(?:disable\s+wake\s*word|wake\s*word\s+off|stop\s+listening)$",
    re.IGNORECASE,
)

_TTS_STATUS_RE = re.compile(r"^(?:(?:voice\s+)?tts\s+status|voice\s+output\s+status|speaker\s+status)$", re.IGNORECASE)
_LIST_VOICES_RE = re.compile(r"^(?:list\s+(?:tts\s+)?voices|available\s+voices)$", re.IGNORECASE)
_TEST_EN_VOICE_RE = re.compile(r"^test\s+english\s+voice$", re.IGNORECASE)
_TEST_HI_VOICE_RE = re.compile(r"^test\s+hindi\s+voice$", re.IGNORECASE)
_STOP_SPEAKING_RE = re.compile(r"^(?:stop\s+speaking|chup\s+ho\s+jao)$", re.IGNORECASE)
_PERS_STATUS_RE = re.compile(r"^personality\s+status$", re.IGNORECASE)
_LIST_PERS_RE = re.compile(r"^list\s+personalities$", re.IGNORECASE)
_SET_PERS_RE = re.compile(r"^set\s+personality\s+(classic|classic_jarvis|friendly|professional|minimal)$", re.IGNORECASE)
_SET_RESP_LANG_RE = re.compile(r"^set\s+response\s+language\s+(english|en|hindi|hi|hinglish)$", re.IGNORECASE)
_SET_ADDR_RE = re.compile(r"^set\s+addressing(?:\s+style)?\s+(sir|maam|ma'am|none|name|custom)$", re.IGNORECASE)
_SET_SPEED_RE = re.compile(r"^set\s+speech\s+speed\s+(\S+)$", re.IGNORECASE)
_TEST_CURR_VOICE_RE = re.compile(r"^test\s+current\s+voice$", re.IGNORECASE)
_QUEUE_STATUS_RE = re.compile(r"^speech\s+queue\s+status$", re.IGNORECASE)
_CLEAR_SPEECH_RE = re.compile(r"^clear\s+pending\s+speech$", re.IGNORECASE)
_CACHE_STATUS_RE = re.compile(r"^(?:voice|speech)\s+cache\s+status$", re.IGNORECASE)


def _match_list_mics(cmd: NormalizedCommand, _deps: dict[str, Any]) -> RuleMatchOutcome | None:
    text = cmd.masked_representation
    if not _LIST_MICS_RE.match(text):
        return None
    return RuleMatchOutcome(
        rule_id="voice.list_mics_rule",
        intent_id="voice.list_mics",
        locale=detect_script_locale(text),
        existing_command_id="voice.list_mics",
        confidence_class=MatchConfidenceClass.EXACT,
        evidence_reasons=("exact_voice_discovery_match",),
    )


def _match_mic_status(cmd: NormalizedCommand, _deps: dict[str, Any]) -> RuleMatchOutcome | None:
    text = cmd.masked_representation
    if not _MIC_STATUS_RE.match(text):
        return None
    return RuleMatchOutcome(
        rule_id="voice.status_rule",
        intent_id="voice.status",
        locale=detect_script_locale(text),
        existing_command_id="voice.status",
        confidence_class=MatchConfidenceClass.EXACT,
        evidence_reasons=("exact_voice_status_match",),
    )


def _match_default_mic(cmd: NormalizedCommand, _deps: dict[str, Any]) -> RuleMatchOutcome | None:
    text = cmd.masked_representation
    if not _DEFAULT_MIC_RE.match(text):
        return None
    return RuleMatchOutcome(
        rule_id="voice.use_default_mic_rule",
        intent_id="voice.use_default_mic",
        locale=detect_script_locale(text),
        existing_command_id="voice.use_default_mic",
        confidence_class=MatchConfidenceClass.EXACT,
        evidence_reasons=("exact_default_mic_match",),
    )


def _match_select_mic(cmd: NormalizedCommand, _deps: dict[str, Any]) -> RuleMatchOutcome | None:
    text = cmd.masked_representation
    if _DEFAULT_MIC_RE.match(text):
        return None
    m = _SELECT_MIC_RE.match(text)
    if not m:
        return None
    target = (m.group(1) or m.group(2) or "").strip()
    if not target:
        return None
    return RuleMatchOutcome(
        rule_id="voice.select_mic_rule",
        intent_id="voice.select_mic",
        locale=detect_script_locale(text),
        existing_command_id="voice.select_mic",
        positional_args=(target,),
        arguments={"target": target},
        confidence_class=MatchConfidenceClass.STRONG_RULE_MATCH,
        evidence_reasons=("parameterized_select_mic_match",),
    )


def _match_test_mic(cmd: NormalizedCommand, _deps: dict[str, Any]) -> RuleMatchOutcome | None:
    text = cmd.masked_representation
    if not _TEST_MIC_RE.match(text):
        return None
    return RuleMatchOutcome(
        rule_id="voice.test_mic_rule",
        intent_id="voice.test_mic",
        locale=detect_script_locale(text),
        existing_command_id="voice.test_mic",
        confidence_class=MatchConfidenceClass.EXACT,
        evidence_reasons=("exact_test_mic_match",),
    )


def _match_cancel_rec(cmd: NormalizedCommand, _deps: dict[str, Any]) -> RuleMatchOutcome | None:
    text = cmd.masked_representation
    if not _CANCEL_REC_RE.match(text):
        return None
    return RuleMatchOutcome(
        rule_id="voice.cancel_rec_rule",
        intent_id="voice.cancel_recording",
        locale=detect_script_locale(text),
        existing_command_id="voice.cancel_recording",
        confidence_class=MatchConfidenceClass.EXACT,
        evidence_reasons=("exact_cancel_recording_match",),
    )


def _match_discard_rec(cmd: NormalizedCommand, _deps: dict[str, Any]) -> RuleMatchOutcome | None:
    text = cmd.masked_representation
    if not _DISCARD_REC_RE.match(text):
        return None
    return RuleMatchOutcome(
        rule_id="voice.discard_rec_rule",
        intent_id="voice.discard_recording",
        locale=detect_script_locale(text),
        existing_command_id="voice.discard_recording",
        confidence_class=MatchConfidenceClass.EXACT,
        evidence_reasons=("exact_discard_recording_match",),
    )


def _match_vad_status(cmd: NormalizedCommand, _deps: dict[str, Any]) -> RuleMatchOutcome | None:
    text = cmd.masked_representation
    if not _VAD_STATUS_RE.match(text):
        return None
    return RuleMatchOutcome(
        rule_id="voice.vad_status_rule",
        intent_id="voice.vad_status",
        locale=detect_script_locale(text),
        existing_command_id="voice.vad_status",
        confidence_class=MatchConfidenceClass.EXACT,
        evidence_reasons=("exact_vad_status_match",),
    )


def _match_calibrate_noise(cmd: NormalizedCommand, _deps: dict[str, Any]) -> RuleMatchOutcome | None:
    text = cmd.masked_representation
    if not _CALIBRATE_NOISE_RE.match(text):
        return None
    return RuleMatchOutcome(
        rule_id="voice.calibrate_noise_rule",
        intent_id="voice.calibrate_noise",
        locale=detect_script_locale(text),
        existing_command_id="voice.calibrate_noise",
        confidence_class=MatchConfidenceClass.EXACT,
        evidence_reasons=("exact_calibrate_noise_match",),
    )


def _match_stt_status(cmd: NormalizedCommand, _deps: dict[str, Any]) -> RuleMatchOutcome | None:
    text = cmd.masked_representation
    if not _STT_STATUS_RE.match(text):
        return None
    return RuleMatchOutcome(
        rule_id="voice.stt_status_rule",
        intent_id="voice.stt_status",
        locale=detect_script_locale(text),
        existing_command_id="voice.stt_status",
        confidence_class=MatchConfidenceClass.EXACT,
        evidence_reasons=("exact_stt_status_match",),
    )


def _match_normalizer_status(cmd: NormalizedCommand, _deps: dict[str, Any]) -> RuleMatchOutcome | None:
    text = cmd.masked_representation
    if not _NORM_STATUS_RE.match(text):
        return None
    return RuleMatchOutcome(
        rule_id="voice.normalizer_status_rule",
        intent_id="voice.normalizer_status",
        locale=detect_script_locale(text),
        existing_command_id="voice.normalizer_status",
        confidence_class=MatchConfidenceClass.EXACT,
        evidence_reasons=("exact_voice_normalizer_status_match",),
    )


def _match_routing_status(cmd: NormalizedCommand, _deps: dict[str, Any]) -> RuleMatchOutcome | None:
    text = cmd.masked_representation
    if not _ROUTE_STATUS_RE.match(text):
        return None
    return RuleMatchOutcome(
        rule_id="voice.routing_status_rule",
        intent_id="voice.routing_status",
        locale=detect_script_locale(text),
        existing_command_id="voice.routing_status",
        confidence_class=MatchConfidenceClass.EXACT,
        evidence_reasons=("exact_voice_routing_status_match",),
    )


def _match_transcribe(cmd: NormalizedCommand, _deps: dict[str, Any]) -> RuleMatchOutcome | None:
    text = cmd.masked_representation
    if not _TRANSCRIBE_RE.match(text):
        return None
    return RuleMatchOutcome(
        rule_id="voice.transcribe_rule",
        intent_id="voice.transcribe",
        locale=detect_script_locale(text),
        existing_command_id="voice.transcribe",
        confidence_class=MatchConfidenceClass.EXACT,
        evidence_reasons=("exact_voice_transcribe_match",),
    )


def _match_provider_status(cmd: NormalizedCommand, _deps: dict[str, Any]) -> RuleMatchOutcome | None:
    text = cmd.masked_representation
    if not _PROVIDER_STATUS_RE.match(text):
        return None
    return RuleMatchOutcome(
        rule_id="voice.provider_status_rule",
        intent_id="voice.provider_status",
        locale=detect_script_locale(text),
        existing_command_id="voice.provider_status",
        confidence_class=MatchConfidenceClass.EXACT,
        evidence_reasons=("exact_provider_status_match",),
    )


def _match_select_provider(cmd: NormalizedCommand, _deps: dict[str, Any]) -> RuleMatchOutcome | None:
    text = cmd.masked_representation
    m = _SELECT_PROVIDER_RE.match(text)
    if not m:
        return None
    target = m.group(1).strip().lower()
    return RuleMatchOutcome(
        rule_id="voice.select_provider_rule",
        intent_id="voice.select_provider",
        locale=detect_script_locale(text),
        existing_command_id="voice.select_provider",
        positional_args=tuple(target.split()),
        arguments={"provider": target},
        confidence_class=MatchConfidenceClass.STRONG_RULE_MATCH,
        evidence_reasons=("exact_select_provider_match",),
    )


def _match_wake_status(cmd: NormalizedCommand, _deps: dict[str, Any]) -> RuleMatchOutcome | None:
    text = cmd.masked_representation
    if not _WAKE_STATUS_RE.match(text):
        return None
    return RuleMatchOutcome(
        rule_id="voice.wake_status_rule",
        intent_id="voice.wake_status",
        locale=detect_script_locale(text),
        existing_command_id="voice.wake_status",
        confidence_class=MatchConfidenceClass.EXACT,
        evidence_reasons=("exact_wake_status_match",),
    )


def _match_enable_wake(cmd: NormalizedCommand, _deps: dict[str, Any]) -> RuleMatchOutcome | None:
    text = cmd.masked_representation
    if not _ENABLE_WAKE_RE.match(text):
        return None
    return RuleMatchOutcome(
        rule_id="voice.enable_wake_rule",
        intent_id="voice.enable_wake",
        locale=detect_script_locale(text),
        existing_command_id="voice.enable_wake",
        confidence_class=MatchConfidenceClass.EXACT,
        evidence_reasons=("exact_enable_wake_match",),
    )


def _match_disable_wake(cmd: NormalizedCommand, _deps: dict[str, Any]) -> RuleMatchOutcome | None:
    text = cmd.masked_representation
    if not _DISABLE_WAKE_RE.match(text):
        return None
    return RuleMatchOutcome(
        rule_id="voice.disable_wake_rule",
        intent_id="voice.disable_wake",
        locale=detect_script_locale(text),
        existing_command_id="voice.disable_wake",
        confidence_class=MatchConfidenceClass.EXACT,
        evidence_reasons=("exact_disable_wake_match",),
    )


def _match_tts_status(cmd: NormalizedCommand, _deps: dict[str, Any]) -> RuleMatchOutcome | None:
    text = cmd.masked_representation
    if not _TTS_STATUS_RE.match(text):
        return None
    return RuleMatchOutcome(
        rule_id="voice.tts_status_rule",
        intent_id="voice.tts_status",
        locale=detect_script_locale(text),
        existing_command_id="voice.tts_status",
        confidence_class=MatchConfidenceClass.EXACT,
        evidence_reasons=("exact_tts_status_match",),
    )


def _match_list_voices(cmd: NormalizedCommand, _deps: dict[str, Any]) -> RuleMatchOutcome | None:
    text = cmd.masked_representation
    if not _LIST_VOICES_RE.match(text):
        return None
    return RuleMatchOutcome(
        rule_id="voice.list_voices_rule",
        intent_id="voice.list_voices",
        locale=detect_script_locale(text),
        existing_command_id="voice.list_voices",
        confidence_class=MatchConfidenceClass.EXACT,
        evidence_reasons=("exact_list_voices_match",),
    )


def _match_test_en_voice(cmd: NormalizedCommand, _deps: dict[str, Any]) -> RuleMatchOutcome | None:
    text = cmd.masked_representation
    if not _TEST_EN_VOICE_RE.match(text):
        return None
    return RuleMatchOutcome(
        rule_id="voice.test_en_voice_rule",
        intent_id="voice.test_en_voice",
        locale=detect_script_locale(text),
        existing_command_id="voice.test_en_voice",
        confidence_class=MatchConfidenceClass.EXACT,
        evidence_reasons=("exact_test_en_voice_match",),
    )


def _match_test_hi_voice(cmd: NormalizedCommand, _deps: dict[str, Any]) -> RuleMatchOutcome | None:
    text = cmd.masked_representation
    if not _TEST_HI_VOICE_RE.match(text):
        return None
    return RuleMatchOutcome(
        rule_id="voice.test_hi_voice_rule",
        intent_id="voice.test_hi_voice",
        locale=detect_script_locale(text),
        existing_command_id="voice.test_hi_voice",
        confidence_class=MatchConfidenceClass.EXACT,
        evidence_reasons=("exact_test_hi_voice_match",),
    )


def _match_stop_speaking(cmd: NormalizedCommand, _deps: dict[str, Any]) -> RuleMatchOutcome | None:
    text = cmd.masked_representation
    if not _STOP_SPEAKING_RE.match(text):
        return None
    return RuleMatchOutcome(
        rule_id="voice.stop_speaking_rule",
        intent_id="voice.stop_speaking",
        locale=detect_script_locale(text),
        existing_command_id="voice.stop_speaking",
        confidence_class=MatchConfidenceClass.EXACT,
        evidence_reasons=("exact_stop_speaking_match",),
    )


def _match_personality_status(cmd: NormalizedCommand, _deps: dict[str, Any]) -> RuleMatchOutcome | None:
    text = cmd.masked_representation
    if not _PERS_STATUS_RE.match(text):
        return None
    return RuleMatchOutcome("voice.personality_status_rule", "voice.personality_status", detect_script_locale(text), existing_command_id="voice.personality_status", confidence_class=MatchConfidenceClass.EXACT, evidence_reasons=("exact_personality_status_match",))


def _match_list_personalities(cmd: NormalizedCommand, _deps: dict[str, Any]) -> RuleMatchOutcome | None:
    text = cmd.masked_representation
    if not _LIST_PERS_RE.match(text):
        return None
    return RuleMatchOutcome("voice.list_personalities_rule", "voice.list_personalities", detect_script_locale(text), existing_command_id="voice.list_personalities", confidence_class=MatchConfidenceClass.EXACT, evidence_reasons=("exact_list_personalities_match",))


def _match_set_personality(cmd: NormalizedCommand, _deps: dict[str, Any]) -> RuleMatchOutcome | None:
    m = _SET_PERS_RE.match(cmd.masked_representation)
    if not m:
        return None
    return RuleMatchOutcome("voice.set_personality_rule", "voice.set_personality", detect_script_locale(cmd.masked_representation), existing_command_id="voice.set_personality", command_positional_args=(m.group(1),), confidence_class=MatchConfidenceClass.EXACT, evidence_reasons=("exact_set_personality_match",))


def _match_set_response_language(cmd: NormalizedCommand, _deps: dict[str, Any]) -> RuleMatchOutcome | None:
    m = _SET_RESP_LANG_RE.match(cmd.masked_representation)
    if not m:
        return None
    return RuleMatchOutcome("voice.set_response_language_rule", "voice.set_response_language", detect_script_locale(cmd.masked_representation), existing_command_id="voice.set_response_language", command_positional_args=(m.group(1),), confidence_class=MatchConfidenceClass.EXACT, evidence_reasons=("exact_set_response_language_match",))


def _match_set_addressing(cmd: NormalizedCommand, _deps: dict[str, Any]) -> RuleMatchOutcome | None:
    m = _SET_ADDR_RE.match(cmd.masked_representation)
    if not m:
        return None
    return RuleMatchOutcome("voice.set_addressing_rule", "voice.set_addressing", detect_script_locale(cmd.masked_representation), existing_command_id="voice.set_addressing", command_positional_args=(m.group(1),), confidence_class=MatchConfidenceClass.EXACT, evidence_reasons=("exact_set_addressing_match",))


def _match_set_speech_speed(cmd: NormalizedCommand, _deps: dict[str, Any]) -> RuleMatchOutcome | None:
    m = _SET_SPEED_RE.match(cmd.masked_representation)
    if not m:
        return None
    return RuleMatchOutcome("voice.set_speech_speed_rule", "voice.set_speech_speed", detect_script_locale(cmd.masked_representation), existing_command_id="voice.set_speech_speed", command_positional_args=(m.group(1),), confidence_class=MatchConfidenceClass.EXACT, evidence_reasons=("exact_set_speech_speed_match",))


def _match_test_current_voice(cmd: NormalizedCommand, _deps: dict[str, Any]) -> RuleMatchOutcome | None:
    text = cmd.masked_representation
    if not _TEST_CURR_VOICE_RE.match(text):
        return None
    return RuleMatchOutcome("voice.test_current_voice_rule", "voice.test_current_voice", detect_script_locale(text), existing_command_id="voice.test_current_voice", confidence_class=MatchConfidenceClass.EXACT, evidence_reasons=("exact_test_current_voice_match",))


def _match_speech_queue_status(cmd: NormalizedCommand, _deps: dict[str, Any]) -> RuleMatchOutcome | None:
    text = cmd.masked_representation
    if not _QUEUE_STATUS_RE.match(text):
        return None
    return RuleMatchOutcome("voice.speech_queue_status_rule", "voice.speech_queue_status", detect_script_locale(text), existing_command_id="voice.speech_queue_status", confidence_class=MatchConfidenceClass.EXACT, evidence_reasons=("exact_speech_queue_status_match",))


def _match_clear_pending_speech(cmd: NormalizedCommand, _deps: dict[str, Any]) -> RuleMatchOutcome | None:
    text = cmd.masked_representation
    if not _CLEAR_SPEECH_RE.match(text):
        return None
    return RuleMatchOutcome("voice.clear_pending_speech_rule", "voice.clear_pending_speech", detect_script_locale(text), existing_command_id="voice.clear_pending_speech", confidence_class=MatchConfidenceClass.EXACT, evidence_reasons=("exact_clear_pending_speech_match",))


def _match_cache_status(cmd: NormalizedCommand, _deps: dict[str, Any]) -> RuleMatchOutcome | None:
    text = cmd.masked_representation
    if not _CACHE_STATUS_RE.match(text):
        return None
    return RuleMatchOutcome("voice.cache_status_rule", "voice.cache_status", detect_script_locale(text), existing_command_id="voice.cache_status", confidence_class=MatchConfidenceClass.EXACT, evidence_reasons=("exact_cache_status_match",))


def register_voice_rules(registry: RuleRegistry) -> None:
    """Register Part 6.1 deterministic voice capture rules on BrainRouter."""
    specs = (
        (
            "voice.list_mics_rule",
            "voice.list_mics",
            "List microphones",
            ("list microphones", "microphone devices dikhao"),
            (),
            820,
            88,
            _match_list_mics,
        ),
        (
            "voice.status_rule",
            "voice.status",
            "Voice capture status",
            ("voice status", "current microphone batao"),
            (),
            819,
            88,
            _match_mic_status,
        ),
        (
            "voice.use_default_mic_rule",
            "voice.use_default_mic",
            "Use default microphone",
            ("use default microphone",),
            (),
            818,
            88,
            _match_default_mic,
        ),
        (
            "voice.select_mic_rule",
            "voice.select_mic",
            "Select microphone target",
            ("select microphone 1",),
            ("target",),
            817,
            85,
            _match_select_mic,
        ),
        (
            "voice.test_mic_rule",
            "voice.test_mic",
            "Bounded microphone test",
            ("test microphone",),
            (),
            816,
            86,
            _match_test_mic,
        ),
        (
            "voice.cancel_rec_rule",
            "voice.cancel_recording",
            "Cancel active recording",
            ("cancel recording",),
            (),
            815,
            88,
            _match_cancel_rec,
        ),
        (
            "voice.discard_rec_rule",
            "voice.discard_recording",
            "Discard temporary recording",
            ("discard recording",),
            (),
            814,
            88,
            _match_discard_rec,
        ),
        (
            "voice.vad_status_rule",
            "voice.vad_status",
            "Voice VAD status",
            ("vad status", "noise floor status"),
            (),
            813,
            88,
            _match_vad_status,
        ),
        (
            "voice.calibrate_noise_rule",
            "voice.calibrate_noise",
            "Calibrate quiet-room ambient noise",
            ("calibrate microphone", "calibrate noise"),
            (),
            812,
            88,
            _match_calibrate_noise,
        ),
        (
            "voice.stt_status_rule",
            "voice.stt_status",
            "Voice STT status",
            ("stt status", "speech recognition status"),
            (),
            811,
            88,
            _match_stt_status,
        ),
        (
            "voice.transcribe_rule",
            "voice.transcribe",
            "Offline audio transcription preview",
            ("transcribe audio", "voice transcribe"),
            (),
            810,
            88,
            _match_transcribe,
        ),
        (
            "voice.normalizer_status_rule",
            "voice.normalizer_status",
            "Voice normalizer status",
            ("voice normalizer status", "normalizer status"),
            (),
            809,
            88,
            _match_normalizer_status,
        ),
        (
            "voice.routing_status_rule",
            "voice.routing_status",
            "Voice routing status",
            ("voice routing status", "voice execution status"),
            (),
            808,
            88,
            _match_routing_status,
        ),
        (
            "voice.provider_status_rule",
            "voice.provider_status",
            "Speech provider status",
            ("speech provider status", "voice provider status batao"),
            (),
            807,
            88,
            _match_provider_status,
        ),
        (
            "voice.select_provider_rule",
            "voice.select_provider",
            "Select speech recognition provider",
            ("speech provider whisper", "speech provider vosk hindi", "speech provider vosk english"),
            ("provider",),
            806,
            86,
            _match_select_provider,
        ),
        (
            "voice.wake_status_rule",
            "voice.wake_status",
            "Voice mode & wake-word status",
            ("voice mode status", "wake word status"),
            (),
            805,
            88,
            _match_wake_status,
        ),
        (
            "voice.enable_wake_rule",
            "voice.enable_wake",
            "Enable wake word",
            ("enable wake word", "wake word on"),
            (),
            804,
            88,
            _match_enable_wake,
        ),
        (
            "voice.disable_wake_rule",
            "voice.disable_wake",
            "Disable wake word / stop listening",
            ("disable wake word", "stop listening"),
            (),
            803,
            88,
            _match_disable_wake,
        ),
        ("voice.tts_status_rule", "voice.tts_status", "TTS status", ("tts status", "voice output status"), (), 802, 88, _match_tts_status),
        ("voice.list_voices_rule", "voice.list_voices", "List TTS voices", ("list voices", "available voices"), (), 801, 88, _match_list_voices),
        ("voice.test_en_voice_rule", "voice.test_en_voice", "Test English voice", ("test english voice",), (), 800, 88, _match_test_en_voice),
        ("voice.test_hi_voice_rule", "voice.test_hi_voice", "Test Hindi voice", ("test hindi voice",), (), 799, 88, _match_test_hi_voice),
        ("voice.stop_speaking_rule", "voice.stop_speaking", "Stop speaking", ("stop speaking", "chup ho jao"), (), 798, 88, _match_stop_speaking),
        ("voice.personality_status_rule", "voice.personality_status", "Personality status", ("personality status",), (), 797, 88, _match_personality_status),
        ("voice.list_personalities_rule", "voice.list_personalities", "List personalities", ("list personalities",), (), 796, 88, _match_list_personalities),
        ("voice.set_personality_rule", "voice.set_personality", "Set personality", ("set personality classic", "set personality friendly"), (), 795, 88, _match_set_personality),
        ("voice.set_response_language_rule", "voice.set_response_language", "Set response language", ("set response language hindi", "set response language hinglish"), (), 794, 88, _match_set_response_language),
        ("voice.set_addressing_rule", "voice.set_addressing", "Set addressing style", ("set addressing style sir", "set addressing style none"), (), 793, 88, _match_set_addressing),
        ("voice.set_speech_speed_rule", "voice.set_speech_speed", "Set speech speed", ("set speech speed 1.0",), (), 792, 88, _match_set_speech_speed),
        ("voice.test_current_voice_rule", "voice.test_current_voice", "Test current voice", ("test current voice",), (), 791, 88, _match_test_current_voice),
        ("voice.speech_queue_status_rule", "voice.speech_queue_status", "Speech queue status", ("speech queue status",), (), 790, 88, _match_speech_queue_status),
        ("voice.clear_pending_speech_rule", "voice.clear_pending_speech", "Clear pending speech", ("clear pending speech",), (), 789, 88, _match_clear_pending_speech),
        ("voice.cache_status_rule", "voice.cache_status", "Voice cache status", ("voice cache status",), (), 788, 88, _match_cache_status),
    )
    for rid, iid, summary, aliases, req_slots, prio, spec, matcher in specs:
        registry.register(
            RuleDefinition(
                rule_id=rid,
                intent_id=iid,
                locale="multilingual",
                pattern_summary=summary,
                supported_aliases=aliases,
                target_tool_id=None,
                required_slots=req_slots,
                priority=prio,
                specificity=spec,
                matcher=matcher,
            )
        )
