"""Idle resource admission & heavy-worker coordination for optional wake listening."""

from __future__ import annotations

from dataclasses import dataclass

from jarvis_lite.brain.local_model.inference_service import _SHARED_HEAVY_COORDINATOR
from jarvis_lite.brain.local_model.resource_policy import HeavyWorkerCoordinator
from jarvis_lite.config.schema import JarvisConfig
from jarvis_lite.core.resource_budget import ResourceBudgetManager


@dataclass(frozen=True)
class WakeResourceDecision:
    admitted: bool
    reason: str
    profile: str
    available_ram_mb: float | None = None


def evaluate_wake_resource_admission(
    *,
    config: JarvisConfig,
    budget_manager: ResourceBudgetManager,
    coordinator: HeavyWorkerCoordinator | None = None,
) -> WakeResourceDecision:
    """Enforce profile & RAM admission before keeping wake listening armed."""
    profile = str(config.performance.profile or "auto").strip().lower()
    coord = coordinator or _SHARED_HEAVY_COORDINATOR
    active_heavy = coord.active_owner
    if active_heavy is not None and config.voice.wakeword.suspend_during_recognition:
        return WakeResourceDecision(
            False,
            f"Heavy speech/AI worker '{active_heavy}' is active; wake listening suspended.",
            profile=profile,
        )

    adm = budget_manager.evaluate_operation(
        "speech_recognition",
        estimated_ram_mb=95.0,
        requested_threads=1,
    )
    if adm.decision == "REJECTED":
        return WakeResourceDecision(
            False,
            f"Insufficient memory/CPU budget for continuous wake mode: {'; '.join(adm.reasons)}",
            profile=profile,
            available_ram_mb=getattr(adm, "available_ram_mb", None),
        )
    return WakeResourceDecision(
        True,
        "Resource admission satisfied for opt-in wake listening.",
        profile=profile,
        available_ram_mb=getattr(adm, "available_ram_mb", None),
    )
