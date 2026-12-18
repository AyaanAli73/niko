"""Future Phase 05 Part 5.2 local AI planner interface (strictly disabled in Part 5.1)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol

from jarvis_lite.brain.models import RoutingDecision, RoutingRequest


class PlannerProvider(Protocol):
    """Protocol for future offline local model planners (Part 5.2+)."""

    @property
    def provider_id(self) -> str: ...

    def is_available(self) -> bool: ...

    def propose(self, request: RoutingRequest, context: Any, deadline: float | None = None) -> RoutingDecision | None: ...

    def cancel(self, request_id: str) -> bool: ...


@dataclass(frozen=True)
class PlannerStatus:
    provider_id: str
    implemented: bool
    available: bool
    status_label: str  # NOT_IMPLEMENTED | DISABLED | NOT_CONFIGURED
    message: str


class NullPlannerProvider:
    """Explicit disabled provider used during Part 5.1 (zero model loading)."""

    @property
    def provider_id(self) -> str:
        return "none"

    def is_available(self) -> bool:
        return False

    def status(self) -> PlannerStatus:
        return PlannerStatus(
            provider_id="none",
            implemented=False,
            available=False,
            status_label="NOT_IMPLEMENTED",
            message="Local AI brain planner (Part 5.2 llama.cpp + Qwen2.5-0.5B-Instruct) is not implemented yet.",
        )

    def propose(
        self,
        request: RoutingRequest,
        context: Any = None,
        deadline: float | None = None,
    ) -> RoutingDecision | None:
        return None

    def cancel(self, request_id: str) -> bool:
        return False
