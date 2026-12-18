"""Independent Emergency Stop latch & cleanup coordinator (Phase 09 Part 9.1)."""

from __future__ import annotations

import threading
import time
from typing import Any, Callable

from jarvis_lite.agent.errors import AgentError


class AgentEmergencyStopCoordinator:
    """Independent latch that bypasses normal queues, AI inference, and TTS."""

    def __init__(
        self,
        *,
        require_cleanup_before_reset: bool = True,
        latch_until_explicit_reset: bool = True,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._require_cleanup_before_reset = require_cleanup_before_reset
        self._latch_until_explicit_reset = latch_until_explicit_reset
        self._clock = clock
        self._lock = threading.Lock()
        self._latched = False
        self._triggered_at_monotonic: float | None = None
        self._reason = ""
        self._cleanup_verified = True
        self._hooks: list[Callable[[str], bool]] = []

    @property
    def is_latched(self) -> bool:
        with self._lock:
            return self._latched

    @property
    def cleanup_verified(self) -> bool:
        with self._lock:
            return self._cleanup_verified

    def register_stop_hook(self, hook: Callable[[str], bool]) -> None:
        """Register synchronous stop/cleanup hook (returns True if cleanup verified)."""
        with self._lock:
            self._hooks.append(hook)

    def trigger_stop(self, reason: str = "User triggered emergency stop") -> dict[str, Any]:
        """Set latch immediately and run registered stop/cleanup hooks."""
        t0 = self._clock()
        with self._lock:
            self._latched = True
            self._triggered_at_monotonic = t0
            self._reason = reason
            hooks = list(self._hooks)

        all_clean = True
        for hook in hooks:
            try:
                if hook(reason) is False:
                    all_clean = False
            except Exception:  # noqa: BLE001
                all_clean = False

        with self._lock:
            self._cleanup_verified = all_clean
            elapsed_ms = round((self._clock() - t0) * 1000.0, 3)

        return {
            "latched": True,
            "reason": reason,
            "cleanup_verified": all_clean,
            "signaling_latency_ms": elapsed_ms,
        }

    def reset_stop(self, *, explicit_approval: bool) -> dict[str, Any]:
        """Clear emergency-stop latch only after explicit approval & verified cleanup."""
        with self._lock:
            if not self._latched:
                return {"latched": False, "reset": False, "message": "Emergency stop was not active."}
            if not explicit_approval:
                raise AgentError("PERMISSION_DENIED", "Explicit trusted approval is required to reset emergency stop.")
            if self._require_cleanup_before_reset and not self._cleanup_verified:
                raise AgentError(
                    "CLEANUP_UNVERIFIED",
                    "Cannot reset emergency stop while native worker or input cleanup remains unverified.",
                )
            self._latched = False
            self._reason = ""
            return {"latched": False, "reset": True, "cleanup_verified": True}

    def get_status(self) -> dict[str, Any]:
        with self._lock:
            return {
                "latched": self._latched,
                "reason": self._reason,
                "triggered_at_monotonic": self._triggered_at_monotonic,
                "cleanup_verified": self._cleanup_verified,
                "latch_until_explicit_reset": self._latch_until_explicit_reset,
            }
