"""Primary hardware audit orchestration logic."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from diagnostics.audio_devices import AudioDeviceInfo, collect_audio_devices
from diagnostics.baseline import BaselineMetrics, run_baseline_sampling
from diagnostics.hardware import (
    CPUInfo,
    GPUInfo,
    MemoryInfo,
    StorageInfo,
    collect_cpu_info,
    collect_gpu_info,
    collect_memory_info,
    collect_storage_info,
)
from diagnostics.prerequisites import PrerequisiteStatus, collect_prerequisites
from diagnostics.profile_selector import select_profile
from diagnostics.report import HardwareAuditReport, utc_iso_timestamp
from diagnostics.system_info import SystemInfo, collect_system_info


def run_hardware_audit(
    sample_seconds: float = 5.0,
    scenario: str = "idle",
    project_path: Path | None = None,
) -> HardwareAuditReport:
    """Execute the full hardware & compatibility audit, isolating optional failures."""
    warnings: list[str] = []
    errors: list[str] = []

    # 1. System Info
    try:
        sys_info = collect_system_info()
        warnings.extend(sys_info.compatibility_notes)
    except Exception as exc:  # noqa: BLE001
        errors.append(f"System info detection failed: {exc}")
        sys_info = SystemInfo(
            os_name="unknown",
            windows_edition=None,
            windows_version=None,
            windows_build=None,
            os_architecture="unknown",
            python_architecture="unknown",
            python_version="unknown",
            supports_x64_runtime=False,
            is_os_compatible=False,
            compatibility_notes=["System info collection failed."],
        )

    # 2. CPU Info
    try:
        cpu_info = collect_cpu_info()
    except Exception as exc:  # noqa: BLE001
        errors.append(f"CPU detection failed: {exc}")
        cpu_info = CPUInfo(
            manufacturer=None,
            model_name=None,
            architecture="unknown",
            physical_cores=None,
            logical_processors=None,
            current_utilization_percent=None,
            avg_utilization_percent=None,
            current_freq_mhz=None,
            max_freq_mhz=None,
            avx_support="unknown",
            avx2_support="unknown",
            sse42_support="unknown",
            instruction_detection_method="failed",
        )

    # 3. Memory Info
    try:
        mem_info = collect_memory_info()
    except Exception as exc:  # noqa: BLE001
        errors.append(f"Memory detection failed: {exc}")
        mem_info = MemoryInfo(
            total_mib=None,
            available_mib=None,
            used_mib=None,
            usage_percent=None,
            swap_total_mib=None,
            swap_used_mib=None,
            swap_percent=None,
            high_memory_pressure=False,
        )

    # 4. Storage Info
    try:
        storage_info = collect_storage_info(project_path=project_path)
    except Exception as exc:  # noqa: BLE001
        errors.append(f"Storage detection failed: {exc}")
        storage_info = StorageInfo(
            system_drive=None,
            project_drive=None,
            drives_differ=False,
        )

    # 5. GPU Info (optional)
    try:
        gpus = collect_gpu_info()
    except Exception as exc:  # noqa: BLE001
        warnings.append(f"GPU detection failed (non-blocking): {exc}")
        gpus = [
            GPUInfo(
                name="unknown",
                adapter_type="unknown",
                vram_mib=None,
                detection_status="failed",
            )
        ]

    # 6. Audio Devices (optional)
    try:
        audio_info = collect_audio_devices()
        warnings.extend(audio_info.warnings)
    except Exception as exc:  # noqa: BLE001
        warnings.append(f"Audio device enumeration failed (non-blocking): {exc}")
        audio_info = AudioDeviceInfo(
            enumeration_status="failed",
            verification_status="manual_verification_required",
            warnings=[str(exc)],
        )

    # 7. Prerequisites
    try:
        prereq_status = collect_prerequisites()
    except Exception as exc:  # noqa: BLE001
        warnings.append(f"Prerequisite check failed: {exc}")
        prereq_status = PrerequisiteStatus(items=[], all_required_available=False)

    # 8. Baseline Sampling
    try:
        baseline = run_baseline_sampling(
            duration_seconds=sample_seconds,
            scenario=scenario,
        )
    except Exception as exc:  # noqa: BLE001
        warnings.append(f"Baseline sampling failed: {exc}")
        baseline = BaselineMetrics(
            scenario=scenario,
            duration_seconds=0.0,
            sample_count=0,
            avg_cpu_percent=None,
            peak_cpu_percent=None,
            avg_available_ram_mib=None,
            min_available_ram_mib=None,
            memory_pressure="unknown",
        )

    # 9. Profile Recommendation
    recommendation = select_profile(
        system=sys_info,
        cpu=cpu_info,
        memory=mem_info,
        storage=storage_info,
        baseline=baseline,
    )
    warnings.extend(recommendation.warnings)

    # Deduplicate warnings while preserving order
    unique_warnings = list(dict.fromkeys(warnings))

    blocking = not sys_info.supports_x64_runtime or storage_info.budget_status == "critical"
    overall_compat = "FAILED" if blocking else ("WARNING" if unique_warnings else "PASS")
    compatibility: dict[str, Any] = {
        "overall_status": overall_compat,
        "os_compatible": sys_info.is_os_compatible,
        "x64_runtime_supported": sys_info.supports_x64_runtime,
        "storage_budget_status": storage_info.budget_status,
        "required_prerequisites_met": prereq_status.all_required_available,
    }

    audit_status = "completed" if not errors else "partial"

    return HardwareAuditReport(
        timestamp=utc_iso_timestamp(),
        audit_status=audit_status,
        scenario=scenario,
        system=sys_info.to_dict(),
        cpu=cpu_info.to_dict(),
        memory=mem_info.to_dict(),
        storage=storage_info.to_dict(),
        graphics=[g.to_dict() for g in gpus],
        audio=audio_info.to_dict(),
        prerequisites=prereq_status.to_dict(),
        baseline=baseline.to_dict(),
        compatibility=compatibility,
        profile_recommendation=recommendation.to_dict(),
        warnings=unique_warnings,
        errors=errors,
    )
