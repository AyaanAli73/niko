"""CPU inference profile selection, ResourceBudgetManager admission, and heavy-worker locking."""

from __future__ import annotations

import os
import threading
from dataclasses import dataclass

from jarvis_lite.brain.local_model.errors import MODEL_RESOURCE_INSUFFICIENT, LocalModelError
from jarvis_lite.brain.local_model.models import CpuProfileSettings
from jarvis_lite.config.schema import JarvisConfig
from jarvis_lite.core.resource_budget import AdmissionDecision, ResourceBudgetManager

_PROFILE_DEFAULTS: dict[str, tuple[int, int, int, int, int]] = {
    # profile -> (context_tokens, min_threads, max_threads, max_output_tokens, idle_unload_seconds)
    "ultra_lite": (512, 1, 2, 96, 30),
    "balanced": (1024, 2, 4, 128, 120),
    "enhanced": (2048, 4, 6, 256, 180),
}


@dataclass(frozen=True)
class HeavyWorkerPermit:
    owner_id: str
    acquired_at: float


class HeavyWorkerCoordinator:
    """Process-local lock enforcing the single heavy-worker policy."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._active_owner: str | None = None

    @property
    def active_owner(self) -> str | None:
        with self._lock:
            return self._active_owner

    def try_acquire(self, owner_id: str) -> bool:
        with self._lock:
            if self._active_owner is not None and self._active_owner != owner_id:
                return False
            self._active_owner = owner_id
            return True

    def release(self, owner_id: str) -> None:
        with self._lock:
            if self._active_owner == owner_id:
                self._active_owner = None


def resolve_cpu_profile(
    config: JarvisConfig | None,
    *,
    effective_profile: str = "balanced",
    physical_cores: int | None = None,
    estimated_base_ram_mb: int = 720,
) -> CpuProfileSettings:
    """Compute bounded CPU profile respecting physical cores, PerformanceConfig, and AIRuntimeConfig."""
    prof = (effective_profile or "balanced").strip().lower()
    ctx_def, _t_min, t_cap, out_def, idle_def = _PROFILE_DEFAULTS.get(
        prof, _PROFILE_DEFAULTS["balanced"]
    )
    logical = os.cpu_count() or 2
    phys = physical_cores or max(1, logical // 2)

    if config is not None:
        rt = config.ai.runtime
        gen = config.ai.generation
        perf = config.performance
        ctx = min(ctx_def if perf.profile != "auto" else rt.context_tokens, rt.context_tokens, 2048)
        threads = max(1, min(rt.threads, perf.max_cpu_threads, t_cap, phys))
        max_out = min(out_def, gen.max_output_tokens)
        idle_s = min(rt.idle_unload_seconds, idle_def if prof == "ultra_lite" else rt.idle_unload_seconds)
    else:
        ctx = ctx_def
        threads = max(1, min(2, t_cap, phys))
        max_out = out_def
        idle_s = idle_def

    # Add modest KV cache estimate proportional to short context
    est_ram = int(estimated_base_ram_mb + (ctx / 1024.0) * 96)
    return CpuProfileSettings(
        profile_name=prof,
        context_tokens=ctx,
        threads=threads,
        max_output_tokens=max_out,
        parallel_slots=1,
        gpu_layers=0,
        idle_unload_seconds=idle_s,
        estimated_ram_mb=est_ram,
    )


def evaluate_model_resource_admission(
    config: JarvisConfig,
    cpu_profile: CpuProfileSettings,
) -> AdmissionDecision:
    """Consult existing ResourceBudgetManager before loading the local LLM."""
    mgr = ResourceBudgetManager(config.performance)
    dec = mgr.evaluate_operation(
        "local_llm",
        estimated_ram_mb=float(cpu_profile.estimated_ram_mb),
        requested_threads=cpu_profile.threads,
    )
    if dec.decision not in {"ALLOWED", "ALLOWED_WITH_WARNING"}:
        raise LocalModelError(
            "; ".join(dec.reasons) or "System resources insufficient for local LLM loading.",
            MODEL_RESOURCE_INSUFFICIENT,
        )
    return dec
