"""Bounded sounddevice audio playback controller with half-duplex mic/wake suspension hooks."""

from __future__ import annotations

import logging
import threading
import time
from typing import Any

from jarvis_lite.config.schema import JarvisConfig
from jarvis_lite.core.logging_setup import LOGGER_NAMESPACE
from jarvis_lite.voice.capture_session import is_cancel_triggered
from jarvis_lite.voice.synthesis.errors import TtsError
from jarvis_lite.voice.synthesis.models import SpeechWaveform


def enumerate_output_devices() -> list[dict[str, Any]]:
    """Read-only enumeration of host audio playback endpoints (never plays sound)."""
    try:
        import sounddevice as sd  # type: ignore[import-untyped]
    except Exception:  # noqa: BLE001
        return []
    out: list[dict[str, Any]] = []
    for idx, dev in enumerate(sd.query_devices()):
        if int(dev.get("max_output_channels", 0)) > 0:
            out.append(
                {
                    "index": idx,
                    "name": str(dev.get("name", "")),
                    "channels": int(dev.get("max_output_channels", 0)),
                    "default_samplerate": float(dev.get("default_samplerate", 0.0)),
                }
            )
    return out


class SpeakerController:
    """Plays bounded PCM16 waveforms cleanly via owned sounddevice OutputStream without mutating OS volume."""

    def __init__(
        self,
        *,
        config: JarvisConfig,
        wake_controller: Any = None,
        capture_manager: Any = None,
        playback_backend: Any = None,
    ) -> None:
        self._config = config
        self._wake_controller = wake_controller
        self._capture_manager = capture_manager
        self._playback_backend = playback_backend
        self._logger = logging.getLogger(LOGGER_NAMESPACE)
        self._lock = threading.RLock()
        self._playing = False
        self._cancel_event = threading.Event()
        self._active_stream: Any = None

    @property
    def is_playing(self) -> bool:
        with self._lock:
            return self._playing

    def attach_wake_controller(self, wake_controller: Any) -> None:
        with self._lock:
            self._wake_controller = wake_controller

    def attach_capture_manager(self, capture_manager: Any) -> None:
        with self._lock:
            self._capture_manager = capture_manager

    def stop_playback(self) -> bool:
        """Immediately halt JARVIS-owned audio playback without touching unrelated Windows apps."""
        self._cancel_event.set()
        with self._lock:
            stream = self._active_stream
        if stream is not None:
            try:
                stream.abort()
            except Exception:  # noqa: BLE001
                pass
            return True
        return self._playing

    def play_waveform(
        self,
        waveform: SpeechWaveform,
        *,
        cancel_token: Any = None,
    ) -> tuple[str, float]:
        """Play validated PCM16 waveform with half-duplex wake/mic suspension and immediate cancellation."""
        t0 = time.monotonic()
        self._cancel_event.clear()
        p_cfg = self._config.voice.tts.playback

        # Half-duplex check: refuse to open playback on top of active microphone capture unless suspended cleanly
        if p_cfg.suspend_recognition and self._capture_manager is not None:
            if getattr(self._capture_manager, "is_recording", False):
                raise TtsError(
                    "TTS_PLAYBACK_FAILED",
                    "Microphone capture is active; aborting TTS playback to preserve half-duplex separation.",
                )

        wake_was_armed = False
        if p_cfg.suspend_wakeword and self._wake_controller is not None:
            try:
                wst = self._wake_controller.get_status()
                wake_was_armed = wst.get("state") in {"ARMED", "POSSIBLE_WAKE"}
                self._wake_controller.suspend_wake_listening(reason="assistant_playback")
            except Exception:  # noqa: BLE001
                pass

        with self._lock:
            self._playing = True
        try:
            if self._cancel_event.is_set() or is_cancel_triggered(cancel_token):
                return "cancelled", (time.monotonic() - t0) * 1000.0

            if self._playback_backend is not None:
                status = self._playback_backend(waveform, cancel_event=self._cancel_event, cancel_token=cancel_token)
                return str(status), (time.monotonic() - t0) * 1000.0

            import sounddevice as sd  # type: ignore[import-untyped]

            dev_arg: Any = None if p_cfg.output_device in {"", "default"} else p_cfg.output_device
            stream = sd.RawOutputStream(
                samplerate=waveform.sample_rate,
                channels=waveform.channels,
                dtype="int16",
                device=dev_arg,
            )
            with self._lock:
                self._active_stream = stream
            try:
                stream.start()
                # Feed bounded 100ms chunks so cancellation interrupts promptly (<100ms)
                chunk_bytes = max(320, (waveform.sample_rate * 2) // 10)
                if chunk_bytes % 2:
                    chunk_bytes += 1
                data = waveform.pcm16_bytes
                for off in range(0, len(data), chunk_bytes):
                    if self._cancel_event.is_set() or is_cancel_triggered(cancel_token):
                        stream.abort()
                        return "cancelled", (time.monotonic() - t0) * 1000.0
                    stream.write(data[off : off + chunk_bytes])
                stream.stop()
                return "completed", (time.monotonic() - t0) * 1000.0
            finally:
                try:
                    stream.close()
                except Exception:  # noqa: BLE001
                    pass
                with self._lock:
                    if self._active_stream is stream:
                        self._active_stream = None
        except Exception as exc:  # noqa: BLE001
            raise TtsError("TTS_PLAYBACK_FAILED", f"Audio playback failed cleanly: {exc}") from exc
        finally:
            with self._lock:
                self._playing = False
            if p_cfg.suspend_wakeword and self._wake_controller is not None and wake_was_armed:
                # Apply post-playback cooldown and respect emergency stop / explicit opt-in locks inside WakeActivationController
                time.sleep(max(0.0, float(p_cfg.post_playback_cooldown_ms) / 1000.0))
                try:
                    self._wake_controller.resume_wake_listening(explicit_user_action=False)
                except Exception:  # noqa: BLE001
                    pass
