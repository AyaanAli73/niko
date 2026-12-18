"""Coordinated WakeActivationController owning bounded pre-roll, single-mic exclusivity, TTS hooks, & emergency stop."""

from __future__ import annotations

import collections
import threading
import time
from typing import Any, Callable

from jarvis_lite.config.schema import JarvisConfig
from jarvis_lite.core.resource_budget import ResourceBudgetManager
from jarvis_lite.voice.wakeword.detector import WakeDebounceDetector
from jarvis_lite.voice.wakeword.lifecycle import validate_wake_transition
from jarvis_lite.voice.wakeword.models import (
    WakeCaptureOutcome,
    WakeFramePrediction,
    WakewordLifecycleState,
)
from jarvis_lite.voice.wakeword.provider import (
    WAKE_FRAME_BYTES,
    BaseWakeWordProvider,
    DisabledWakeProvider,
    WakeFrameAssembler,
)
from jarvis_lite.voice.wakeword.resource_policy import evaluate_wake_resource_admission

_LOCKED_SUSPEND_REASONS = frozenset({"emergency_stop", "session_lock", "privacy_failure", "user_disable"})


class WakeActivationController:
    """Coordinates opt-in Hey Jarvis detection without opening duplicate mic streams or auto-executing tools."""

    def __init__(
        self,
        *,
        config: JarvisConfig,
        budget_manager: ResourceBudgetManager,
        provider: BaseWakeWordProvider | None = None,
        clock_fn: Callable[[], float] = time.monotonic,
    ) -> None:
        self._config = config
        self._budget_manager = budget_manager
        self._provider: BaseWakeWordProvider = provider or DisabledWakeProvider()
        self._clock = clock_fn
        self._lock = threading.RLock()

        self._state = WakewordLifecycleState.DISABLED
        self._user_opted_in = False
        self._suspend_reason: str | None = None
        self._requires_explicit_reenable = False
        self._request_generation = 0
        self._mic_stream_active = False

        wcfg = config.voice.wakeword
        self._detector = WakeDebounceDetector(
            phrase_id=wcfg.phrase,
            threshold=wcfg.threshold,
            consecutive_detection_frames=wcfg.consecutive_detection_frames,
            cooldown_seconds=wcfg.cooldown_seconds,
            clock_fn=clock_fn,
        )
        self._assembler = WakeFrameAssembler(frame_bytes=WAKE_FRAME_BYTES)

        # Bounded pre-roll ring buffer holding strictly <= pre_roll_ms of 16kHz/mono/PCM16 (32 bytes/ms)
        max_preroll_bytes = max(WAKE_FRAME_BYTES, int(wcfg.pre_roll_ms) * 32)
        self._max_preroll_frames = max(1, max_preroll_bytes // WAKE_FRAME_BYTES)
        self._preroll_frames: collections.deque[bytes] = collections.deque(maxlen=self._max_preroll_frames)
        self._last_prediction: WakeFramePrediction | None = None

    @property
    def state(self) -> WakewordLifecycleState:
        with self._lock:
            return self._state

    @property
    def request_generation(self) -> int:
        with self._lock:
            return self._request_generation

    @property
    def is_listening_indicator_visible(self) -> bool:
        with self._lock:
            return self._state in {
                WakewordLifecycleState.ARMED,
                WakewordLifecycleState.POSSIBLE_WAKE,
                WakewordLifecycleState.WAKE_DETECTED,
                WakewordLifecycleState.WAITING_FOR_COMMAND,
                WakewordLifecycleState.CAPTURING_COMMAND,
            }

    @property
    def mic_stream_active(self) -> bool:
        with self._lock:
            return self._mic_stream_active

    def enable_wake_listening(
        self,
        *,
        explicit_user_action: bool,
        qualified: bool = True,
        mic_format_supported: bool = True,
    ) -> WakewordLifecycleState:
        """Arm wake listening only on explicit user opt-in with verified provider & resource budget."""
        with self._lock:
            if not explicit_user_action:
                raise PermissionError("Wake-word listening requires explicit local user authorization.")
            if not mic_format_supported:
                self._state = validate_wake_transition(self._state, WakewordLifecycleState.DISABLED)
                return self._state
            if self._config.voice.wakeword.require_idle_resource_qualification and not qualified:
                self._state = validate_wake_transition(self._state, WakewordLifecycleState.RESOURCE_BLOCKED)
                return self._state

            adm = evaluate_wake_resource_admission(
                config=self._config,
                budget_manager=self._budget_manager,
            )
            if not adm.admitted:
                self._state = validate_wake_transition(self._state, WakewordLifecycleState.RESOURCE_BLOCKED)
                return self._state

            self._state = validate_wake_transition(self._state, WakewordLifecycleState.INITIALIZING)
            if not self._provider.is_available() or not self._provider.initialize():
                self._state = validate_wake_transition(self._state, WakewordLifecycleState.FAILED)
                return self._state

            self._user_opted_in = True
            self._requires_explicit_reenable = False
            self._suspend_reason = None
            self._mic_stream_active = True
            self._preroll_frames.clear()
            self._assembler.reset()
            self._detector.reset()
            self._request_generation += 1
            self._state = validate_wake_transition(self._state, WakewordLifecycleState.ARMED)
            return self._state

    def disable_wake_listening(self) -> WakewordLifecycleState:
        """Immediately stop wake listening, clear transient pre-roll RAM, and mark mic closed."""
        with self._lock:
            self._user_opted_in = False
            self._mic_stream_active = False
            self._suspend_reason = "user_disable"
            self._request_generation += 1
            self._preroll_frames.clear()
            self._assembler.reset()
            self._detector.reset()
            self._provider.shutdown()
            self._state = WakewordLifecycleState.DISABLED
            return self._state

    def suspend_wake_listening(self, *, reason: str = "assistant_playback") -> WakewordLifecycleState:
        """Suspend wake listening cleanly during TTS playback, PTT capture, STT inference, lock, or stop."""
        with self._lock:
            self._suspend_reason = reason
            self._mic_stream_active = False
            self._request_generation += 1
            self._preroll_frames.clear()
            self._assembler.reset()
            self._provider.reset()
            if reason in _LOCKED_SUSPEND_REASONS:
                self._requires_explicit_reenable = True
                self._user_opted_in = False
            if self._state != WakewordLifecycleState.DISABLED:
                self._state = validate_wake_transition(self._state, WakewordLifecycleState.SUSPENDED)
            return self._state

    def resume_wake_listening(self, *, explicit_user_action: bool = False) -> WakewordLifecycleState:
        """Resume ONLY if still permitted; emergency stop / session lock require explicit re-enable."""
        with self._lock:
            if self._requires_explicit_reenable and not explicit_user_action:
                return self._state
            if not self._user_opted_in and not explicit_user_action:
                return WakewordLifecycleState.DISABLED
            if self._state != WakewordLifecycleState.SUSPENDED:
                return self._state
            if explicit_user_action:
                self._user_opted_in = True
                self._requires_explicit_reenable = False
            self._detector.reset(
                enter_cooldown_seconds=(
                    self._config.voice.wakeword.post_playback_cooldown_seconds
                    if self._suspend_reason == "assistant_playback"
                    else 0.0
                )
            )
            self._suspend_reason = None
            self._mic_stream_active = True
            self._state = validate_wake_transition(self._state, WakewordLifecycleState.ARMED)
            return self._state

    def emergency_stop(self) -> WakewordLifecycleState:
        """Immediately halt active wake listening/capture and require explicit re-enable."""
        return self.suspend_wake_listening(reason="emergency_stop")

    def on_manual_ptt_start(self) -> WakewordLifecycleState:
        """Hand single microphone ownership cleanly over to explicit Push-to-Talk."""
        return self.suspend_wake_listening(reason="manual_push_to_talk")

    def on_manual_ptt_complete(self) -> WakewordLifecycleState:
        """Return cleanly according to policy without starting if user stopped or locked."""
        return self.resume_wake_listening(explicit_user_action=False)

    def feed_audio_chunk(
        self,
        pcm_bytes: bytes,
        *,
        now_monotonic: float | None = None,
    ) -> WakeCaptureOutcome | None:
        """Feed authorized 16kHz/mono/PCM16 chunk; returns WakeCaptureOutcome if triggered."""
        with self._lock:
            if self._state not in {
                WakewordLifecycleState.ARMED,
                WakewordLifecycleState.POSSIBLE_WAKE,
            }:
                return None

            frames = self._assembler.push(pcm_bytes)
            for frame in frames:
                self._preroll_frames.append(frame)
                score = self._provider.process_audio_frame(frame)
                pred = self._detector.observe_score(score, now_monotonic=now_monotonic)
                self._last_prediction = pred

                if pred.detection_status == "POSSIBLE":
                    self._state = validate_wake_transition(self._state, WakewordLifecycleState.POSSIBLE_WAKE)
                elif pred.detection_status == "DETECTED":
                    self._state = validate_wake_transition(self._state, WakewordLifecycleState.WAKE_DETECTED)
                    self._request_generation += 1
                    gen = self._request_generation
                    preroll_audio = b"".join(self._preroll_frames)
                    return WakeCaptureOutcome(
                        accepted=True,
                        state=self._state,
                        request_generation=gen,
                        wake_prediction=pred,
                        command_pcm_bytes=preroll_audio,
                        message="Hey Jarvis wake phrase detected; bounded command capture authorized (never auto-executes).",
                    )
                else:
                    self._state = validate_wake_transition(self._state, WakewordLifecycleState.ARMED)
            return None

    def capture_command_after_wake(
        self,
        *,
        expected_generation: int,
        trailing_command_chunks: list[bytes],
        has_speech_after_wake: bool,
        cancelled: bool = False,
    ) -> WakeCaptureOutcome:
        """Finalize bounded command audio following wake detection; skips STT if no command follows."""
        with self._lock:
            if expected_generation != self._request_generation:
                return WakeCaptureOutcome(
                    accepted=False,
                    state=self._state,
                    request_generation=expected_generation,
                    cancelled=True,
                    error_code="WAKE_STALE_GENERATION",
                    message="Ignored stale wake-word capture from superseded request generation.",
                )
            if cancelled or self._state in {WakewordLifecycleState.DISABLED, WakewordLifecycleState.SUSPENDED}:
                self._preroll_frames.clear()
                return WakeCaptureOutcome(
                    accepted=False,
                    state=self._state,
                    request_generation=expected_generation,
                    cancelled=True,
                    error_code="CAPTURE_CANCELLED",
                    message="Wake command capture cancelled cleanly without restarting.",
                )

            self._state = validate_wake_transition(self._state, WakewordLifecycleState.CAPTURING_COMMAND)
            if not has_speech_after_wake and not any(trailing_command_chunks):
                self._state = validate_wake_transition(self._state, WakewordLifecycleState.COOLDOWN)
                if self._user_opted_in:
                    self._state = validate_wake_transition(self._state, WakewordLifecycleState.ARMED)
                return WakeCaptureOutcome(
                    accepted=False,
                    state=self._state,
                    request_generation=expected_generation,
                    timed_out_no_command=True,
                    message="Command start timeout after wake phrase; skipped unnecessary speech inference.",
                )

            max_bytes = int(self._config.voice.wakeword.maximum_command_seconds * 32000)
            combined = bytearray(b"".join(self._preroll_frames))
            for ch in trailing_command_chunks:
                if len(combined) >= max_bytes:
                    break
                combined.extend(ch[: max(0, max_bytes - len(combined))])

            self._state = validate_wake_transition(self._state, WakewordLifecycleState.TRANSCRIBING)
            return WakeCaptureOutcome(
                accepted=True,
                state=self._state,
                request_generation=expected_generation,
                wake_prediction=self._last_prediction,
                command_pcm_bytes=bytes(combined),
                message="Bounded post-wake command PCM ready for VAD & preview/confirm voice routing.",
            )

    def finalize_command_cycle(self) -> WakewordLifecycleState:
        """Transition cleanly back to COOLDOWN -> ARMED (only if still explicitly enabled)."""
        with self._lock:
            self._preroll_frames.clear()
            self._assembler.reset()
            self._provider.reset()
            if self._state in {
                WakewordLifecycleState.TRANSCRIBING,
                WakewordLifecycleState.REVIEW_REQUIRED,
                WakewordLifecycleState.CAPTURING_COMMAND,
                WakewordLifecycleState.WAITING_FOR_COMMAND,
            }:
                self._state = validate_wake_transition(self._state, WakewordLifecycleState.COOLDOWN)
            if self._state == WakewordLifecycleState.COOLDOWN:
                if self._user_opted_in and not self._requires_explicit_reenable:
                    self._state = validate_wake_transition(self._state, WakewordLifecycleState.ARMED)
                else:
                    self._state = validate_wake_transition(self._state, WakewordLifecycleState.DISABLED)
            return self._state

    def get_status(self) -> dict[str, Any]:
        with self._lock:
            return {
                "enabled_in_config": self._config.voice.wakeword.enabled,
                "user_opted_in": self._user_opted_in,
                "state": self._state.value,
                "listening_indicator_visible": self.is_listening_indicator_visible,
                "mic_stream_active": self._mic_stream_active,
                "suspend_reason": self._suspend_reason,
                "requires_explicit_reenable": self._requires_explicit_reenable,
                "request_generation": self._request_generation,
                "threshold": self._config.voice.wakeword.threshold,
                "consecutive_detection_frames": self._config.voice.wakeword.consecutive_detection_frames,
                "cooldown_seconds": self._config.voice.wakeword.cooldown_seconds,
                "pre_roll_ms": self._config.voice.wakeword.pre_roll_ms,
                "provider": self._provider.get_status(),
            }
