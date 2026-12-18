"""Hardware & CPU instruction compatibility evaluation reusing Phase 01 diagnostics."""

from __future__ import annotations

import os
import shutil
from pathlib import Path

from diagnostics.hardware import collect_memory_info, detect_cpu_instructions
from diagnostics.system_info import collect_system_info
from jarvis_lite.brain.local_model.models import CpuCompatibilityReport

try:
    import psutil  # type: ignore[import-untyped]
except ImportError:
    psutil = None  # type: ignore[assignment]


def check_cpu_compatibility(*, project_root: Path | None = None, gpu_layers: int = 0) -> CpuCompatibilityReport:
    """Assess OS x64, CPU instruction sets (SSE4.2/AVX/AVX2), RAM, and free storage without spawning slow shells."""
    sys_info = collect_system_info()
    avx_s, avx2_s, sse42_s, _method = detect_cpu_instructions()
    mem_info = collect_memory_info()

    phys_cores: int | None = psutil.cpu_count(logical=False) if psutil is not None else os.cpu_count()
    log_procs: int | None = (psutil.cpu_count(logical=True) if psutil is not None else os.cpu_count()) or os.cpu_count()

    free_gb: float | None = None
    try:
        usage = shutil.disk_usage(project_root or Path.cwd())
        free_gb = round(usage.free / (1024 * 1024 * 1024), 2)
    except OSError:
        free_gb = None

    sse42 = str(sse42_s).lower() == "supported"
    avx = str(avx_s).lower() == "supported"
    avx2 = str(avx2_s).lower() == "supported"

    issues: list[str] = []
    warnings: list[str] = []

    if gpu_layers != 0:
        issues.append(f"CPU-first runtime requires gpu_layers=0 (got {gpu_layers}).")
    if not sys_info.supports_x64_runtime:
        issues.append("Windows x64 operating system and 64-bit Python interpreter are required.")
    if not sse42 and not avx and not avx2:
        issues.append("CPU does not report SSE4.2, AVX, or AVX2 support required for prebuilt llama.cpp x64 CPU binaries.")
    elif avx and not avx2:
        warnings.append("CPU supports AVX without AVX2; AVX2-only binaries may fail with illegal instruction.")
    elif not avx:
        warnings.append("CPU lacks AVX; ensure a baseline no-AVX / SSE4.2 CPU build of llama.cpp is selected.")

    if mem_info.available_mib is not None and mem_info.available_mib < 1024:
        warnings.append(f"Low available physical memory ({mem_info.available_mib:.0f} MiB); local LLM inference may be deferred.")

    variant = "win-cpu-x64 (AVX2 supported)" if avx2 else ("win-cpu-x64 (AVX only)" if avx else "win-cpu-x64-noavx")
    return CpuCompatibilityReport(
        compatible=len(issues) == 0,
        os_name=sys_info.os_name,
        os_architecture=sys_info.os_architecture,
        physical_cores=phys_cores,
        logical_processors=log_procs,
        sse42_supported=sse42,
        avx_supported=avx,
        avx2_supported=avx2,
        recommended_runtime_variant=variant,
        total_ram_mb=mem_info.total_mib,
        available_ram_mb=mem_info.available_mib,
        free_disk_gb=free_gb,
        warnings=tuple(warnings),
        issues=tuple(issues),
    )
