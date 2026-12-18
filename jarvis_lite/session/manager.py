"""In-memory session manager (no raw command history persisted to disk)."""

from __future__ import annotations

import time
import uuid
from datetime import datetime, timezone
from typing import Any

from jarvis_lite.session.models import SessionState


class SessionManager:
    """Manages temporary in-memory session lifecycle and counters."""

    def __init__(self, language: str = "hinglish") -> None:
        self._state = SessionState(
            session_id=str(uuid.uuid4()),
            created_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
            started_monotonic=time.monotonic(),
            language=language,
        )

    @property
    def state(self) -> SessionState:
        return self._state

    @property
    def session_id(self) -> str:
        return self._state.session_id

    def record_result(self, command_id: str | None, status: str) -> None:
        self._state.total_commands += 1
        self._state.last_command_id = command_id
        self._state.last_status = status
        if status in {"SUCCESS", "WARNING"}:
            self._state.success_count += 1
        else:
            self._state.failed_count += 1

    def request_exit(self) -> None:
        self._state.exit_requested = True

    def get_summary(self) -> dict[str, Any]:
        return self._state.to_summary_dict(time.monotonic())

    def close(self) -> None:
        self._state.exit_requested = True
