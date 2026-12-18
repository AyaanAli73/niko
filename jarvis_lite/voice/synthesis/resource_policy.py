"""Resource coordination between Kokoro TTS, Whisper/Vosk STT, and Qwen local LLM."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from jarvis_lite.brain.local_model.inference_service import _SHARED_HEAVY_COORDINATOR
from jarvis_lite.brain.local_model.models import ModelLifecycleState
from jarvis_lite.brain.local_model.resource_policy import HeavyWorkerCoordinator
from jarvis_lite.config.schema import JarvisConfig
from jarvis_lite.core.resource_budget import ResourceBudgetManager
from jarvis_lite.voice.synthesis.errors import TtsError


@dataclass
class TtsResourceReservation:
    owner_id: str
    coordinator: HeavyWorkerCoordinator
    released: bool = False

    def release(self) -> None:
        if not self.released:
            self.released = True
            self.coordinator.release(self.owner_id)


def acquire_tts_worker_resources(
    *,
    config: JarvisConfig,
    budget_manager: ResourceBudgetManager,
    owner_id: str = "kokoro_onnx",
    estimated_ram_mb: float = 280.0,
    qwen_service: Any = None,
    coordinator: HeavyWorkerCoordinator | None = None,
) -> TtsResourceReservation:
    """Enforce ResourceBudgetManager & single-heavy-worker mutual exclusion cleanly."""
    coord = coordinator or _SHARED_HEAVY_COORDINATOR
    active = coord.active_owner
    if active is not None and active != owner_id:
        raise TtsError(
            "TTS_RESOURCE_BLOCKED",
            f"Heavy worker slot currently occupied by '{active}'; deferring neural TTS synthesis.",
        )

    if qwen_service is not None:
        q_state = getattr(qwen_service, "state", None)
        if q_state == ModelLifecycleState.GENERATING:
            raise TtsError(
                "TTS_RESOURCE_BLOCKED",
                "Local LLM Qwen is actively generating; deferring Kokoro synthesis.",
            )
        adm_pre = budget_manager.evaluate_operation(
            "speech_synthesis",
            estimated_ram_mb=estimated_ram_mb,
            requested_threads=config.voice.tts.kokoro.cpu_threads,
        )
        if (adm_pre.decision == "REJECTED" or config.performance.max_heavy_workers == 1) and q_state == ModelLifecycleState.READY:
            if hasattr(qwen_service, "unload_model"):
                qwen_service.unload_model()

    if not coord.try_acquire(owner_id):
        raise TtsError(
            "TTS_RESOURCE_BLOCKED",
            "Could not reserve heavy-worker slot for neural speech synthesis.",
        )

    try:
        adm = budget_manager.evaluate_operation(
            "speech_synthesis",
            estimated_ram_mb=estimated_ram_mb,
            requested_threads=config.voice.tts.kokoro.cpu_threads,
        )
        if adm.decision == "REJECTED":
            raise TtsError(
                "TTS_RESOURCE_BLOCKED",
                f"Insufficient RAM/CPU budget for Kokoro ONNX TTS: {'; '.join(adm.reasons)}",
            )
        return TtsResourceReservation(owner_id=owner_id, coordinator=coord)
    except Exception:
        coord.release(owner_id)
        raise
