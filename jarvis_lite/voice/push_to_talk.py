"""Push-to-talk controller enforcing hold/release, debounce, focus loss, and cancellation."""

from __future__ import annotations

import threading
from typing import Any

from jarvis_lite.tools.contracts import TrustedInputSource
from jarvis_lite.voice.capture import VoiceCaptureManager
from jarvis_lite.voice.models import CaptureRequest, CaptureResult, CaptureSessionInfo


class PushToTalkController:
    """Explicit user press/release controller preventing repeated key-down auto-restarts."""

    def __init__(self, manager: VoiceCaptureManager) -> None:
        self._manager = manager
        self._lock = threading.Lock()
        self._pressed = False

    @property
    def is_pressed(self) -> bool:
        with self._lock:
            return self._pressed

    def press(
        self,
        *,
        requested_device: str | None = None,
        max_duration_seconds: float | None = None,
        export_wav: bool = False,
        cancel_token: Any = None,
        input_source: TrustedInputSource = TrustedInputSource.DESKTOP_GUI,
    ) -> CaptureSessionInfo | None:
        """Start recording on initial press; ignore OS key-repeat press events while held."""
        with self._lock:
            if self._pressed or self._manager.is_recording:
                return None
            self._pressed = True
        try:
            return self._manager.start_capture(
                CaptureRequest(
                    trigger_mode="push_to_talk",
                    requested_device=requested_device,
                    max_duration_seconds=max_duration_seconds,
                    export_wav=export_wav,
                    cancel_token=cancel_token,
                ),
                input_source=input_source,
            )
        except Exception:
            with self._lock:
                self._pressed = False
            raise

    def release(self) -> CaptureResult | None:
        """Stop recording cleanly upon user release."""
        with self._lock:
            was_pressed = self._pressed
            self._pressed = False
        if not was_pressed and not self._manager.is_recording:
            return None
        if not self._manager.is_recording:
            return self._manager.last_result
        return self._manager.stop_capture(auto_limit=False)

    def cancel(self) -> CaptureResult | None:
        """Immediately abort active push-to-talk capture and discard audio."""
        with self._lock:
            self._pressed = False
        return self._manager.cancel_capture()

    def on_focus_lost(self) -> CaptureResult | None:
        """Safely stop capture if the push-to-talk window loses focus while held."""
        with self._lock:
            if not self._pressed and not self._manager.is_recording:
                return None
            self._pressed = False
        if self._manager.is_recording:
            return self._manager.stop_capture(auto_limit=False)
        return None
