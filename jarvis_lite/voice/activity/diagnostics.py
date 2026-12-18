"""Read-only VAD diagnostics helper (never activates microphone or loads models)."""

from __future__ import annotations

from typing import Any

from jarvis_lite.config.schema import JarvisConfig
from jarvis_lite.voice.activity.threshold_policy import resolve_effective_thresholds
from jarvis_lite.voice.models import TARGET_CAPTURE_FORMAT


def collect_vad_diagnostics(config: JarvisConfig) -> dict[str, Any]:
    """Summarize VAD capabilities, thresholds, limits, and privacy posture cleanly."""
    vcap = config.voice.capture
    vvad = config.voice.vad
    thresholds = resolve_effective_thresholds(vvad, None)
    return {
        "enabled": vvad.enabled,
        "backend": vvad.backend,
        "capture_enabled": vcap.enabled,
        "canonical_format": TARGET_CAPTURE_FORMAT.to_dict(),
        "frame_duration_ms": vvad.frame_duration_ms,
        "samples_per_frame": (TARGET_CAPTURE_FORMAT.sample_rate * vvad.frame_duration_ms) // 1000,
        "bytes_per_frame": (TARGET_CAPTURE_FORMAT.sample_rate * vvad.frame_duration_ms // 1000) * 2,
        "effective_thresholds_uncalibrated": thresholds.to_dict(),
        "pre_roll_ms": vvad.pre_roll_ms,
        "post_roll_ms": vvad.post_roll_ms,
        "onset_confirmation_ms": vvad.onset_confirmation_ms,
        "trailing_silence_ms": vvad.trailing_silence_ms,
        "initial_activity_timeout_ms": vvad.initial_activity_timeout_ms,
        "minimum_activity_ms": vvad.minimum_activity_ms,
        "post_capture_segmentation_supported": True,
        "live_auto_endpoint_configured": vvad.auto_endpoint_enabled,
        "live_endpoint_requires_canonical_stream": True,
        "preserve_internal_pauses": vvad.preserve_internal_pauses,
        "conservative_trimming": vvad.conservative_trimming,
        "retain_full_capture_on_uncertainty": vvad.retain_full_capture_on_uncertainty,
        "privacy": {
            "save_audio": vvad.save_audio,
            "log_audio_payload": vvad.log_audio_payload,
            "continuous_listening": vcap.continuous_listening,
            "allow_background_recording": vcap.allow_background_recording,
            "wake_word_enabled": vcap.wake_word_enabled,
        },
        "stt_implemented": False,
    }
