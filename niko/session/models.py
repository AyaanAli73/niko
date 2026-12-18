"""In-memory session state models."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any


@dataclass
class SessionState:
    """In-memory session metadata and command counters."""

    session_id: str
    created_at: str
    started_monotonic: float
    language: str = "hinglish"
    total_commands: int = 0
    success_count: int = 0
    failed_count: int = 0
    last_command_id: str | None = None
    last_status: str | None = None
    exit_requested: bool = False

    def duration_seconds(self, now_monotonic: float) -> float:
        return round(max(0.0, now_monotonic - self.started_monotonic), 2)

    def to_summary_dict(self, now_monotonic: float) -> dict[str, Any]:
        return {
            "session_id": self.session_id,
            "created_at": self.created_at,
            "duration_seconds": self.duration_seconds(now_monotonic),
            "language": self.language,
            "total_commands": self.total_commands,
            "success_count": self.success_count,
            "failed_count": self.failed_count,
            "last_command_id": self.last_command_id,
            "last_status": self.last_status,
            "exit_requested": self.exit_requested,
        }

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
