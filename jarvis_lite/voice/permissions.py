"""Fail-closed privacy, feature, and budget authorization for voice capture."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from jarvis_lite.config.schema import JarvisConfig
from jarvis_lite.core.resource_budget import ResourceBudgetManager
from jarvis_lite.tools.contracts import TrustedInputSource
from jarvis_lite.tools.permissions import INTERACTIVE_DIRECT_SOURCES
from jarvis_lite.voice.capture_session import is_cancel_triggered


@dataclass(frozen=True)
class VoiceCapturePermissionDecision:
    """Result of pre-capture authorization and privacy verification."""

    allowed: bool
    error_code: str | None
    message: str
    remediation: str = ""


class VoiceCapturePermissionService:
    """Enforces explicit opt-in, push-to-talk, privacy locks, cancellation, and memory budgets."""

    def __init__(self, budget_manager: ResourceBudgetManager | None = None) -> None:
        self._budget = budget_manager

    def evaluate_capture_start(
        self,
        *,
        config: JarvisConfig,
        input_source: TrustedInputSource,
        trigger_mode: str,
        cancel_token: Any = None,
    ) -> VoiceCapturePermissionDecision:
        vcap = config.voice.capture

        # 1. Explicit voice capture opt-in required
        if not vcap.enabled:
            return VoiceCapturePermissionDecision(
                allowed=False,
                error_code="VOICE_CAPTURE_DISABLED",
                message="Microphone capture is disabled in configuration (voice.capture.enabled = false).",
                remediation="Enable [voice.capture].enabled = true explicitly in config.toml before recording.",
            )

        # 2. Enforce strict Part 6.1 privacy boundaries
        if (
            vcap.continuous_listening
            or vcap.allow_background_recording
            or vcap.start_recording_on_launch
            or vcap.wake_word_enabled
            or not vcap.push_to_talk
            or vcap.save_audio
            or vcap.log_audio_payload
        ):
            return VoiceCapturePermissionDecision(
                allowed=False,
                error_code="MICROPHONE_PERMISSION_DENIED",
                message="Voice capture privacy policy violation detected in configuration.",
                remediation="Restore push-to-talk only defaults and keep background/wake-word/auto-save disabled.",
            )

        # 3. Require explicit interactive/manual trigger from trusted user source (block autonomous AI/workflow activation)
        if input_source not in INTERACTIVE_DIRECT_SOURCES:
            return VoiceCapturePermissionDecision(
                allowed=False,
                error_code="MICROPHONE_PERMISSION_DENIED",
                message=f"Input source '{input_source.value}' is not authorized to activate the microphone.",
                remediation="Microphone capture must be triggered directly by the user via push-to-talk or CLI command.",
            )

        if trigger_mode not in {"push_to_talk", "manual_command", "test_mic"}:
            return VoiceCapturePermissionDecision(
                allowed=False,
                error_code="MICROPHONE_PERMISSION_DENIED",
                message=f"Unsupported capture trigger mode '{trigger_mode}'.",
                remediation="Use push_to_talk, manual_command, or test_mic trigger modes.",
            )

        # 4. Cancellation check
        if is_cancel_triggered(cancel_token):
            return VoiceCapturePermissionDecision(
                allowed=False,
                error_code="CAPTURE_CANCELLED",
                message="Capture cancelled before microphone stream startup.",
                remediation="Reset or clear emergency cancellation before recording again.",
            )

        # 5. Lightweight resource budget check
        if self._budget is not None:
            decision = self._budget.evaluate_operation("command_processing", estimated_ram_mb=8.0)
            if decision.decision == "REJECTED":
                return VoiceCapturePermissionDecision(
                    allowed=False,
                    error_code="AUDIO_STREAM_START_FAILED",
                    message=f"Resource budget rejected capture: {'; '.join(decision.reasons)}",
                    remediation="Close unused applications to free memory before recording.",
                )

        return VoiceCapturePermissionDecision(
            allowed=True,
            error_code=None,
            message="Voice capture authorized.",
        )
