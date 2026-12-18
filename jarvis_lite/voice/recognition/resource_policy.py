"""Resource admission & one-heavy-worker coordination between Whisper and Qwen."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from jarvis_lite.brain.local_model.inference_service import _SHARED_HEAVY_COORDINATOR
from jarvis_lite.brain.local_model.models import ModelLifecycleState
from jarvis_lite.brain.local_model.resource_policy import HeavyWorkerCoordinator
from jarvis_lite.config.schema import JarvisConfig
from jarvis_lite.core.resource_budget import ResourceBudgetManager
from jarvis_lite.voice.recognition.errors import SttError


@dataclass
class SttResourceReservation:
    owner_id: str
    coordinator: HeavyWorkerCoordinator
    released: bool = False

    def release(self) -> None:
        if not self.released:
            self.released = True
            self.coordinator.release(self.owner_id)


def acquire_stt_worker_resources(
    *,
    config: JarvisConfig,
    budget_manager: ResourceBudgetManager,
    owner_id: str = "whisper_stt",
    estimated_ram_mb: float = 260.0,
    qwen_service: Any = None,
    coordinator: HeavyWorkerCoordinator | None = None,
) -> SttResourceReservation:
    """Enforce ResourceBudgetManager and single heavy-worker policy safely with Qwen."""
    coord = coordinator or _SHARED_HEAVY_COORDINATOR
    active = coord.active_owner
    if active is not None and active != owner_id:
        raise SttError(
            "STT_RESOURCE_BLOCKED",
            f"Heavy worker slot currently occupied by '{active}'; deferring Whisper recognition.",
        )

    # If idle Qwen service is loaded and memory headroom is tight (or policy expects single worker),
    # safely unload idle Qwen without interrupting active generation.
    if qwen_service is not None:
        q_state = getattr(qwen_service, "state", None)
        if q_state == ModelLifecycleState.GENERATING:
            raise SttError(
                "STT_RESOURCE_BLOCKED",
                "Local LLM Qwen is actively generating; refusing to interrupt active inference for Whisper.",
            )
        adm_pre = budget_manager.evaluate_operation(
            "speech_recognition",
            estimated_ram_mb=estimated_ram_mb,
            requested_threads=config.voice.stt.threads,
        )
        if (adm_pre.decision == "REJECTED" or config.performance.max_heavy_workers == 1) and q_state == ModelLifecycleState.READY:
            if hasattr(qwen_service, "unload_model"):
                qwen_service.unload_model()

    if not coord.try_acquire(owner_id):
        raise SttError(
            "STT_RESOURCE_BLOCKED",
            "Could not reserve single heavy-worker execution slot for Whisper.",
        )

    try:
        adm = budget_manager.evaluate_operation(
            "speech_recognition",
            estimated_ram_mb=estimated_ram_mb,
            requested_threads=config.voice.stt.threads,
        )
        if adm.decision == "REJECTED":
            raise SttError(
                "STT_RESOURCE_BLOCKED",
                f"Insufficient RAM/CPU budget for Whisper recognition: {'; '.join(adm.reasons)}",
            )
        return SttResourceReservation(owner_id=owner_id, coordinator=coord)
    except Exception:
        coord.release(owner_id)
        raise
