"""Unified single-use, session/argument/target-bound tool confirmation coordinator."""

from __future__ import annotations

import hashlib
import json
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from jarvis_lite.tools.errors import ToolPermissionError


def _hash_arguments(arguments: dict[str, Any]) -> str:
    canonical = json.dumps(arguments, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


@dataclass
class ToolConfirmationChallenge:
    confirmation_id: str
    session_id: str
    tool_id: str
    arguments_hash: str
    target_identity: str
    scope: str
    created_monotonic: float
    expires_monotonic: float
    consumed: bool = False
    rejected: bool = False


class ToolConfirmationCoordinator:
    """Enforces single-use, session/tool/argument/target-bound approvals."""

    def __init__(
        self,
        *,
        ttl_seconds: float = 30.0,
        clock_fn: Callable[[], float] = time.monotonic,
    ) -> None:
        self._ttl = max(5.0, ttl_seconds)
        self._clock = clock_fn
        self._challenges: dict[str, ToolConfirmationChallenge] = {}

    def issue(
        self,
        *,
        session_id: str,
        tool_id: str,
        arguments: dict[str, Any],
        target_identity: str = "",
        scope: str = "tool_action",
    ) -> ToolConfirmationChallenge:
        if not session_id:
            raise ToolPermissionError(
                "Interactive session ID is required for confirmation.",
                "CONFIRMATION_REQUIRED",
            )
        now = self._clock()
        cid = str(uuid.uuid4())
        entry = ToolConfirmationChallenge(
            confirmation_id=cid,
            session_id=session_id,
            tool_id=tool_id,
            arguments_hash=_hash_arguments(arguments),
            target_identity=target_identity,
            scope=scope,
            created_monotonic=now,
            expires_monotonic=now + self._ttl,
        )
        self._challenges[cid] = entry
        return entry

    def reject(self, confirmation_id: str, *, session_id: str) -> bool:
        entry = self._challenges.get(confirmation_id)
        if entry is None or entry.session_id != session_id:
            return False
        entry.rejected = True
        return True

    def verify_and_consume(
        self,
        *,
        confirmation_id: str | None,
        session_id: str,
        tool_id: str,
        arguments: dict[str, Any],
        target_identity: str = "",
    ) -> ToolConfirmationChallenge:
        if not confirmation_id:
            raise ToolPermissionError(
                f"Confirmation reference required for '{tool_id}'.",
                "CONFIRMATION_REQUIRED",
            )
        entry = self._challenges.get(confirmation_id)
        if entry is None:
            raise ToolPermissionError("Unknown or missing confirmation token.", "CONFIRMATION_INVALID")
        if entry.consumed:
            raise ToolPermissionError("Confirmation token has already been consumed.", "CONFIRMATION_INVALID")
        if entry.rejected:
            raise ToolPermissionError("Confirmation token was rejected by the user.", "CONFIRMATION_INVALID")
        if entry.session_id != session_id:
            raise ToolPermissionError("Cross-session confirmation reuse is forbidden.", "CONFIRMATION_INVALID")
        if self._clock() > entry.expires_monotonic:
            raise ToolPermissionError("Confirmation token has expired.", "CONFIRMATION_EXPIRED")
        if entry.tool_id != tool_id:
            raise ToolPermissionError(
                f"Confirmation is bound to '{entry.tool_id}', not '{tool_id}'.",
                "CONFIRMATION_INVALID",
            )
        if entry.arguments_hash != _hash_arguments(arguments):
            raise ToolPermissionError(
                "Confirmation invalidated because tool arguments changed.",
                "CONFIRMATION_INVALID",
            )
        if entry.target_identity != target_identity:
            raise ToolPermissionError(
                "Confirmation invalidated because target identity changed.",
                "TARGET_CHANGED",
            )
        entry.consumed = True
        return entry
