"""Part 6.4 voice review, clarification, session context, and trusted command bridge."""

from jarvis_lite.voice.interaction.command_bridge import VoiceCommandBridge
from jarvis_lite.voice.interaction.critical_token_guard import (
    CriticalTokenAudit,
    audit_critical_tokens,
)
from jarvis_lite.voice.interaction.diagnostics import (
    collect_voice_normalization_diagnostics,
    collect_voice_routing_diagnostics,
)
from jarvis_lite.voice.interaction.errors import (
    VOICE_INTERACTION_ERROR_CODES,
    VoiceInteractionError,
)
from jarvis_lite.voice.interaction.execution_policy import (
    VoiceConfirmationManager,
    is_tool_destructive,
    resolve_voice_execution_mode,
)
from jarvis_lite.voice.interaction.models import (
    ReviewedTranscript,
    VoiceClarificationPrompt,
    VoiceConfirmationRecord,
    VoiceExecutionMode,
    VoicePipelineResult,
    VoicePipelineStatus,
    VoiceProposal,
    hash_canonical_arguments,
)
from jarvis_lite.voice.interaction.recognition_quality import (
    QualityGateDecision,
    assess_recognition_for_routing,
)
from jarvis_lite.voice.interaction.transcript_review import TranscriptReviewCoordinator
from jarvis_lite.voice.interaction.voice_clarification import (
    build_voice_clarification,
    format_intent_ambiguity_clarification,
    format_missing_target_clarification,
    format_stale_context_clarification,
)
from jarvis_lite.voice.interaction.voice_session import (
    ContextualResolutionOutcome,
    VoiceCommandSession,
    VoiceContextTarget,
)

__all__ = [
    "ContextualResolutionOutcome",
    "CriticalTokenAudit",
    "QualityGateDecision",
    "ReviewedTranscript",
    "TranscriptReviewCoordinator",
    "VOICE_INTERACTION_ERROR_CODES",
    "VoiceClarificationPrompt",
    "VoiceCommandBridge",
    "VoiceCommandSession",
    "VoiceConfirmationManager",
    "VoiceConfirmationRecord",
    "VoiceContextTarget",
    "VoiceExecutionMode",
    "VoiceInteractionError",
    "VoicePipelineResult",
    "VoicePipelineStatus",
    "VoiceProposal",
    "assess_recognition_for_routing",
    "audit_critical_tokens",
    "build_voice_clarification",
    "collect_voice_normalization_diagnostics",
    "collect_voice_routing_diagnostics",
    "format_intent_ambiguity_clarification",
    "format_missing_target_clarification",
    "format_stale_context_clarification",
    "hash_canonical_arguments",
    "is_tool_destructive",
    "resolve_voice_execution_mode",
]
