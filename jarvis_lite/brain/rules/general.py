"""Emergency stop, session/shell control, system diagnostics, restricted power, and question distinction rules."""

from __future__ import annotations

import re
from typing import Any

from jarvis_lite.brain.argument_parser import detect_script_locale
from jarvis_lite.brain.models import MatchConfidenceClass, NormalizedCommand
from jarvis_lite.brain.rule_registry import RuleDefinition, RuleMatchOutcome, RuleRegistry

_STOP_AUTOMATION_RE = re.compile(
    r"^(?:(?:stop|cancel|abort)\s+(?:all\s+|active\s+)?(?:automation|task|tasks|workflow|the\s+workflow|pdf\s+(?:extraction|reading|search)|document\s+(?:reading|extraction)|file\s+search)"
    r"|emergency\s+stop"
    r"|(?:automation|workflow|file\s+search|pdf\s+reading|document\s+reading)\s+rok\s+do"
    r"|(?:ऑटोमेशन|वर्कफ्लो|पीडीएफ\s+पढ़ना)\s+रोक\s+दो)$",
    re.IGNORECASE,
)

_EXISTING_SHELL_COMMANDS: tuple[tuple[re.Pattern[str], str, str, str], ...] = (
    (re.compile(r"^(?:help|commands|show\s+commands|madad|मदद)$", re.IGNORECASE), "assistant.help", "general.help", "exact"),
    (re.compile(r"^(?:hi|hello|hey|namaste|good\s+(?:morning|afternoon|evening)|how\s+are\s+you|kaise\s+ho|नमस्ते)$", re.IGNORECASE), "assistant.greet", "general.greet", "greet"),
    (re.compile(r"^(?:about|about\s+jarvis|who\s+are\s+you)$", re.IGNORECASE), "assistant.about", "general.about", "about"),
    (re.compile(r"^(?:version|jarvis\s+version)$", re.IGNORECASE), "assistant.version", "general.version", "version"),
    (re.compile(r"^(?:capabilities|what\s+can\s+you\s+do)$", re.IGNORECASE), "assistant.capabilities", "general.capabilities", "caps"),
    (re.compile(r"^(?:doctor|system\s+doctor|run\s+doctor|health\s+check|check\s+health)$", re.IGNORECASE), "diagnostics.doctor", "diagnostics.doctor", "doctor"),
    (re.compile(r"^(?:config|show\s+config|config\s+summary)$", re.IGNORECASE), "diagnostics.config", "config.summary", "cfg"),
    (re.compile(r"^(?:session|session\s+info|session\s+status)$", re.IGNORECASE), "session.status", "session.info", "session"),
    (re.compile(r"^(?:clear|cls|clear\s+screen)$", re.IGNORECASE), "session.clear", "session.clear", "clear"),
    (re.compile(r"^(?:exit|quit|bye|goodbye|band\s+ho\s+jao)$", re.IGNORECASE), "session.exit", "session.exit", "exit"),
    (re.compile(r"^(?:system\s+status|status)$", re.IGNORECASE), "assistant.status", "system.status", "status"),
    (re.compile(r"^(?:(?:show|check|get)\s+)?(?:cpu|cpu\s+usage|cpu\s+status)$", re.IGNORECASE), "system.cpu", "system.cpu", "cpu"),
    (re.compile(r"^(?:(?:show|check|get)\s+)?(?:ram|memory|memory\s+usage|ram\s+status)$", re.IGNORECASE), "system.memory", "system.memory", "ram"),
    (re.compile(r"^(?:(?:show|check|get)\s+)?(?:storage|disk|disk\s+space)$", re.IGNORECASE), "system.storage", "system.storage", "storage"),
    (re.compile(r"^(?:(?:show|check|get)\s+)?(?:resources|resource\s+usage)$", re.IGNORECASE), "system.resources", "system.resources", "resources"),
    (re.compile(r"^(?:battery|battery\s+status|battery\s+kitni\s+hai)$", re.IGNORECASE), "system.battery", "battery.status", "battery"),
    (re.compile(r"^(?:network\s+status|internet\s+status|wifi\s+status)$", re.IGNORECASE), "network.status", "network.status", "net_status"),
    (re.compile(r"^(?:diagnose\s+network|network\s+diagnose|internet\s+check\s+karo)$", re.IGNORECASE), "network.diagnose", "network.diagnose", "net_diag"),
    (re.compile(r"^(?:model\s+status|local\s+ai\s+status|ai\s+status|model\s+info)$", re.IGNORECASE), "ai.model_status", "model.status", "model_status"),
    (re.compile(r"^(?:model\s+load|local\s+ai\s+load|load\s+model)$", re.IGNORECASE), "ai.model_load", "model.load", "model_load"),
    (re.compile(r"^(?:model\s+unload|local\s+ai\s+unload|unload\s+model|local\s+ai\s+band\s+karo)$", re.IGNORECASE), "ai.model_unload", "model.unload", "model_unload"),
    (re.compile(r"^(?:model\s+test|local\s+ai\s+test)$", re.IGNORECASE), "ai.model_test", "model.test", "model_test"),
    (re.compile(r"^(?:planner\s+status|ai\s+planner\s+status)$", re.IGNORECASE), "ai.planner_status", "planner.status", "planner_status"),
    (re.compile(r"^(?:planner\s+pending|pending\s+proposals|pending\s+ai)$", re.IGNORECASE), "ai.planner_pending", "planner.pending", "planner_pending"),
    (re.compile(r"^(?:planner\s+cancel|cancel\s+ai\s+action)$", re.IGNORECASE), "ai.planner_cancel", "planner.cancel", "planner_cancel"),
)

_POWER_RULES: tuple[tuple[re.Pattern[str], str, str], ...] = (
    (re.compile(r"^(?:shutdown\s+(?:computer|pc|system)|computer\s+band\s+karo|pc\s+band\s+karo|shut\s+down\s+pc)$", re.IGNORECASE), "power.shutdown", "power.shutdown"),
    (re.compile(r"^(?:restart\s+(?:computer|pc|system)|pc\s+restart\s+karo|computer\s+restart\s+karo)$", re.IGNORECASE), "power.restart", "power.restart"),
    (re.compile(r"^(?:sleep\s+(?:computer|pc|system)|pc\s+sleep\s+par\s+daalo)$", re.IGNORECASE), "power.sleep", "power.sleep"),
    (re.compile(r"^(?:lock\s+(?:computer|pc|screen|system)|screen\s+lock\s+karo)$", re.IGNORECASE), "power.lock", "power.lock"),
)

_CONVERSATIONAL_QUESTION_RE = re.compile(
    r"^(?:(?:what|why|how|who|when|where|explain|define|describe|tell\s+me\s+about|write\s+an?\s+essay)\b"
    r"|is\s+[a-z0-9\s]+\s+(?:a\s+good|better|fast|free|safe)\b"
    r"|kya\s+hai\b|kaise\s+kaam\s+karta\s+hai)",
    re.IGNORECASE,
)


def _match_stop(cmd: NormalizedCommand, _deps: dict[str, Any]) -> RuleMatchOutcome | None:
    if _STOP_AUTOMATION_RE.match(cmd.masked_representation):
        return RuleMatchOutcome(
            rule_id="general_stop_automation",
            intent_id="assistant.stop",
            locale=detect_script_locale(cmd.masked_representation),
            tool_id="automation.stop",
            arguments={},
            confidence_class=MatchConfidenceClass.EXACT,
            evidence_reasons=("emergency_stop_matched",),
        )
    return None


def _match_shell_or_system(cmd: NormalizedCommand, _deps: dict[str, Any]) -> RuleMatchOutcome | None:
    text = cmd.masked_representation
    for pat, intent_id, cmd_or_tool, tag in _EXISTING_SHELL_COMMANDS:
        if pat.match(text):
            tool_id = cmd_or_tool if intent_id in {
                "system.cpu", "system.memory", "system.storage", "system.resources",
                "system.battery", "diagnostics.doctor", "network.status", "network.diagnose",
            } else None
            existing_id = None if tool_id else cmd_or_tool
            return RuleMatchOutcome(
                rule_id=f"general_{tag}",
                intent_id=intent_id,
                locale=detect_script_locale(text),
                tool_id=tool_id,
                existing_command_id=existing_id,
                arguments={},
                confidence_class=MatchConfidenceClass.EXACT,
                evidence_reasons=("exact_system_or_shell_match",),
            )
    return None


def _match_power(cmd: NormalizedCommand, _deps: dict[str, Any]) -> RuleMatchOutcome | None:
    text = cmd.masked_representation
    for pat, intent_id, tool_id in _POWER_RULES:
        if pat.match(text):
            return RuleMatchOutcome(
                rule_id=f"general_{tool_id.replace('.', '_')}",
                intent_id=intent_id,
                locale=detect_script_locale(text),
                tool_id=tool_id,
                arguments={},
                confidence_class=MatchConfidenceClass.EXACT,
                evidence_reasons=("restricted_power_command_matched",),
            )
    return None


def _match_conversational(cmd: NormalizedCommand, _deps: dict[str, Any]) -> RuleMatchOutcome | None:
    text = cmd.masked_representation
    if _CONVERSATIONAL_QUESTION_RE.match(text) or cmd.original_text.strip().endswith("?"):
        return RuleMatchOutcome(
            rule_id="general_conversational_question",
            intent_id="assistant.help",
            locale=detect_script_locale(text),
            confidence_class=MatchConfidenceClass.NO_MATCH,
            is_conversational_only=True,
            unsupported_reason="General conversational explanations or open questions require the local AI model planned for Phase 05 Part 5.2 (not enabled yet).",
        )
    return None


def register_general_rules(registry: RuleRegistry) -> None:
    registry.register(
        RuleDefinition(
            rule_id="general_stop_automation",
            intent_id="assistant.stop",
            locale="multilingual",
            pattern_summary="Emergency stop, workflow stop, and active task cancellation",
            supported_aliases=("stop automation", "emergency stop", "stop workflow", "workflow rok do"),
            target_tool_id="automation.stop",
            required_slots=(),
            priority=1000,
            specificity=100,
            matcher=_match_stop,
        )
    )
    for _pat, intent_id, cmd_or_tool, tag in _EXISTING_SHELL_COMMANDS:
        tool_id = cmd_or_tool if intent_id in {
            "system.cpu", "system.memory", "system.storage", "system.resources",
            "system.battery", "diagnostics.doctor", "network.status", "network.diagnose",
        } else None
        registry.register(
            RuleDefinition(
                rule_id=f"general_{tag}",
                intent_id=intent_id,
                locale="multilingual",
                pattern_summary=f"Direct shell/system command ({cmd_or_tool})",
                supported_aliases=(),
                target_tool_id=tool_id,
                required_slots=(),
                priority=900,
                specificity=90,
                matcher=_match_shell_or_system,
            )
        )
    for _pat, intent_id, tool_id in _POWER_RULES:
        registry.register(
            RuleDefinition(
                rule_id=f"general_{tool_id.replace('.', '_')}",
                intent_id=intent_id,
                locale="multilingual",
                pattern_summary=f"Restricted power operation ({tool_id})",
                supported_aliases=(),
                target_tool_id=tool_id,
                required_slots=(),
                priority=880,
                specificity=90,
                matcher=_match_power,
            )
        )
    registry.register(
        RuleDefinition(
            rule_id="general_conversational_question",
            intent_id="assistant.help",
            locale="multilingual",
            pattern_summary="Conversational question guard (prevents accidental web search or app launch)",
            supported_aliases=(),
            target_tool_id=None,
            required_slots=(),
            priority=100,
            specificity=50,
            matcher=_match_conversational,
        )
    )
