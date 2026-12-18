"""Exclusive DesktopInputOwnership lease service (Phase 09 Part 9.1)."""

from __future__ import annotations

import threading
import time
import uuid
from dataclasses import dataclass
from typing import Any

from jarvis_lite.agent.errors import AgentError


@dataclass(frozen=True)
class InputOwnershipLease:
    lease_id: str
    owning_job_id: str
    request_generation: int
    ownership_generation: int
    acquisition_timestamp: float
    allowed_operation_scope: str
    cleanup_status: str = "ACTIVE"


class DesktopInputOwnershipService:
    """Authoritative in-process opaque lease for conflicting desktop-input operations."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._active_lease: InputOwnershipLease | None = None
        self._ownership_generation = 0
        self._cleanup_blocked = False
        self._cleanup_reason = ""

    def acquire(
        self,
        *,
        job_id: str,
        request_generation: int,
        allowed_operation_scope: str = "desktop_input",
    ) -> InputOwnershipLease:
        """Acquire exclusive desktop-input lease; never blocks across long native calls."""
        with self._lock:
            if self._cleanup_blocked:
                raise AgentError(
                    "CLEANUP_UNVERIFIED",
                    self._cleanup_reason or "Previous native input cleanup is still unverified.",
                )
            if self._active_lease is not None:
                raise AgentError(
                    "OWNERSHIP_CONFLICT",
                    f"Desktop input is currently owned by job '{self._active_lease.owning_job_id}'.",
                )
            self._ownership_generation += 1
            lease = InputOwnershipLease(
                lease_id=f"lease-{uuid.uuid4().hex[:10]}",
                owning_job_id=job_id,
                request_generation=request_generation,
                ownership_generation=self._ownership_generation,
                acquisition_timestamp=time.monotonic(),
                allowed_operation_scope=allowed_operation_scope,
                cleanup_status="ACTIVE",
            )
            self._active_lease = lease
            return lease

    def validate(self, lease: InputOwnershipLease) -> bool:
        with self._lock:
            return (
                self._active_lease is not None
                and self._active_lease.lease_id == lease.lease_id
                and self._active_lease.owning_job_id == lease.owning_job_id
                and self._active_lease.ownership_generation == lease.ownership_generation
            )

    def mark_cleanup_blocked(self, reason: str) -> None:
        with self._lock:
            self._cleanup_blocked = True
            self._cleanup_reason = reason

    def release(self, lease: InputOwnershipLease, *, cleanup_verified: bool = True, reason: str = "") -> None:
        """Release lease only by the owning job/lease; lock remains blocked if cleanup failed."""
        with self._lock:
            if self._active_lease is None:
                return
            if (
                self._active_lease.lease_id != lease.lease_id
                or self._active_lease.owning_job_id != lease.owning_job_id
            ):
                raise AgentError(
                    "OWNERSHIP_FORGED",
                    f"Job '{lease.owning_job_id}' cannot release lease owned by '{self._active_lease.owning_job_id}'.",
                )
            self._active_lease = None
            if not cleanup_verified:
                self._cleanup_blocked = True
                self._cleanup_reason = reason or "Native input cleanup could not be verified."

    def force_clear_on_verified_cleanup(self) -> None:
        with self._lock:
            self._active_lease = None
            self._cleanup_blocked = False
            self._cleanup_reason = ""

    def get_status(self) -> dict[str, Any]:
        with self._lock:
            return {
                "owned": self._active_lease is not None,
                "owning_job_id": self._active_lease.owning_job_id if self._active_lease else None,
                "ownership_generation": self._ownership_generation,
                "cleanup_blocked": self._cleanup_blocked,
                "cleanup_reason": self._cleanup_reason,
                "process_scope": "single_process_in_memory_lease",
            }
