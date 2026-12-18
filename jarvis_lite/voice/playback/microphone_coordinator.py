"""Half-duplex microphone, wake-word, and push-to-talk coordination during assistant speech."""

from __future__ import annotations

import threading
import time
from typing import Any, Callable

from jarvis_lite.config.schema import VoiceAudioCoordinationConfig
from jarvis_lite.tools.contracts import TrustedInputSource
from jarvis_lite.voice.synthesis.errors import TtsError


class MicrophoneCoordinator:
    """Enforces half-duplex isolation across multi-chunk speech jobs and PTT interruptions."""

    def __init__(
        self,
        *,
        config: VoiceAudioCoordinationConfig,
        wake_controller: Any = None,
        capture_manager: Any = None,
    ) -> None:
        self._config = config
        self._wake_controller = wake_controller
        self._capture_manager = capture_manager
        self._lock = threading.RLock()
        self._suspended_for_playback = False
        self._wake_was_armed = False
        self._emergency_locked = False
        self._user_disabled_listening = False

    def attach(self, *, wake_controller: Any = None, capture_manager: Any = None) -> None:
        with self._lock:
            if wake_controller is not None:
                self._wake_controller = wake_controller
            if capture_manager is not None:
                self._capture_manager = capture_manager

    def mark_emergency_stop(self, active: bool = True) -> None:
        with self._lock:
            self._emergency_locked = bool(active)

    def mark_user_disabled_listening(self, disabled: bool = True) -> None:
        with self._lock:
            self._user_disabled_listening = bool(disabled)

    @property
    def is_suspended_for_playback(self) -> bool:
        with self._lock:
            return self._suspended_for_playback

    def prepare_for_playback(self) -> None:
        """Suspend wake listening & verify microphone is closed before audible playback begins."""
        with self._lock:
            if self._config.suspend_recognition_during_playback and self._capture_manager is not None:
                if getattr(self._capture_manager, "is_recording", False):
                    raise TtsError(
                        "TTS_PLAYBACK_FAILED",
                        "Microphone capture is active; refusing playback to preserve half-duplex separation.",
                    )
            if not self._suspended_for_playback:
                self._wake_was_armed = False
                if self._config.suspend_wakeword_during_playback and self._wake_controller is not None:
                    try:
                        st = self._wake_controller.get_status()
                        self._wake_was_armed = st.get("state") in {"ARMED", "POSSIBLE_WAKE"}
                        self._wake_controller.suspend_wake_listening(reason="assistant_playback")
                    except Exception as exc:  # noqa: BLE001
                        raise TtsError(
                            "TTS_PLAYBACK_FAILED",
                            f"Could not suspend wake listening before playback: {exc}",
                        ) from exc
                self._suspended_for_playback = True

    def finish_playback(self, *, apply_cooldown: bool = True, abort_event: threading.Event | None = None) -> None:
        """Wait bounded cooldown and restore wake listening ONLY if previously armed & still authorized."""
        with self._lock:
            was_suspended = self._suspended_for_playback
            should_resume = (
                was_suspended
                and self._config.suspend_wakeword_during_playback
                and self._config.resume_only_previous_authorized_mode
                and self._wake_was_armed
                and not self._emergency_locked
                and not self._user_disabled_listening
                and self._wake_controller is not None
            )
            self._suspended_for_playback = False
            self._wake_was_armed = False

        if was_suspended and apply_cooldown:
            delay_s = max(0.0, float(self._config.post_playback_cooldown_ms) / 1000.0)
            if abort_event is not None:
                abort_event.wait(delay_s)
            else:
                time.sleep(delay_s)

        if should_resume:
            with self._lock:
                if self._emergency_locked or self._user_disabled_listening:
                    return
            try:
                self._wake_controller.resume_wake_listening(explicit_user_action=False)
            except Exception:  # noqa: BLE001
                pass

    def handle_push_to_talk_interrupt(
        self,
        *,
        ptt_controller: Any,
        stop_playback_fn: Callable[[], dict[str, Any]],
        is_still_pressed_fn: Callable[[], bool],
        input_source: TrustedInputSource = TrustedInputSource.DESKTOP_GUI,
    ) -> dict[str, Any]:
        """Interrupt active speech, verify playback stopped, wait cooldown, then start PTT if still held."""
        stop_rep = stop_playback_fn()
        playback_stopped = bool(stop_rep.get("playback_stopped", True))
        if self._config.require_verified_playback_stop and not playback_stopped:
            return {
                "recording_started": False,
                "reason": "playback_stop_unverified",
                "stop_report": stop_rep,
            }

        # Ensure cooldown completes safely before mic opens
        self.finish_playback(apply_cooldown=True)
        if not is_still_pressed_fn():
            return {
                "recording_started": False,
                "reason": "ptt_released_before_capture",
                "stop_report": stop_rep,
            }

        info = ptt_controller.press(input_source=input_source)
        return {
            "recording_started": info is not None,
            "reason": "started" if info is not None else "already_recording",
            "stop_report": stop_rep,
        }
