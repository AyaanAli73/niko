"""Read-only diagnostics for Part 6.4 Hindi/Hinglish normalization and voice routing policies."""

from __future__ import annotations

from typing import Any

from jarvis_lite.config.schema import JarvisConfig
from jarvis_lite.voice.interaction.execution_policy import resolve_voice_execution_mode
from jarvis_lite.voice.normalization.normalization_service import VoiceTranscriptNormalizer


def collect_voice_normalization_diagnostics(config: JarvisConfig) -> dict[str, Any]:
    """Inspect Part 6.4 normalization capabilities without activating mics or external APIs."""
    vn = config.voice.normalization
    norm = VoiceTranscriptNormalizer(
        config=vn,
        preferred_browser=config.applications.preferred_browser,
    )
    caps = norm.inspect_capabilities()
    return {
        "component": "voice_normalization",
        "overall_status": "HEALTHY" if vn.enabled else "DISABLED",
        **caps,
    }


def collect_voice_routing_diagnostics(
    config: JarvisConfig,
    *,
    stt_assets_verified: bool = False,
) -> dict[str, Any]:
    """Inspect Part 6.4 voice routing enablement, confirmation locks, and execution posture."""
    vr = config.voice.routing
    eff_mode = resolve_voice_execution_mode(config)
    if not vr.enabled:
        status = "DISABLED"
    elif eff_mode.value == "review_and_confirm" and not stt_assets_verified:
        status = "WARNING"
    else:
        status = "HEALTHY"

    return {
        "component": "voice_routing",
        "overall_status": status,
        "enabled": vr.enabled,
        "configured_execution_mode": vr.execution_mode,
        "effective_execution_mode": eff_mode.value,
        "rules_first": vr.rules_first,
        "require_transcript_review": vr.require_transcript_review,
        "require_critical_argument_review": vr.require_critical_argument_review,
        "allow_model_fallback": vr.allow_model_fallback,
        "require_existing_tool_validation": vr.require_existing_tool_validation,
        "allow_voice_confirmation_for_mutations": vr.allow_voice_confirmation_for_mutations,
        "allow_automatic_execution": vr.allow_automatic_execution,
        "allow_destructive_voice_execution": vr.allow_destructive_voice_execution,
        "save_transcripts": vr.save_transcripts,
        "log_raw_transcripts": vr.log_raw_transcripts,
        "stt_assets_verified": stt_assets_verified,
    }
