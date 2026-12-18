"""Hardware profile defaults and integration with Part 1.1 profile_selector."""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from diagnostics.hardware import collect_cpu_info, collect_memory_info, collect_storage_info
from diagnostics.profile_selector import select_profile
from diagnostics.system_info import collect_system_info

SUPPORTED_PROFILES = ("auto", "ultra_lite", "balanced", "enhanced")

PROFILE_DEFAULTS: dict[str, dict[str, Any]] = {
    "ultra_lite": {
        "performance": {
            "max_cpu_threads": 2,
            "max_heavy_workers": 1,
            "memory_soft_limit_mb": 384,
            "memory_hard_limit_mb": 768,
            "min_system_available_memory_mb": 512,
            "model_idle_timeout_seconds": 60,
        },
        "ai": {"context_size": 512, "max_output_tokens": 96},
        "voice": {"cache_max_mb": 16},
        "logging": {"max_file_size_mb": 1, "backup_count": 1},
    },
    "balanced": {
        "performance": {
            "max_cpu_threads": 2,
            "max_heavy_workers": 1,
            "memory_soft_limit_mb": 768,
            "memory_hard_limit_mb": 1536,
            "min_system_available_memory_mb": 768,
            "model_idle_timeout_seconds": 120,
        },
        "ai": {"context_size": 1024, "max_output_tokens": 128},
        "voice": {"cache_max_mb": 32},
        "logging": {"max_file_size_mb": 2, "backup_count": 2},
    },
    "enhanced": {
        "performance": {
            "max_cpu_threads": 4,
            "max_heavy_workers": 1,
            "memory_soft_limit_mb": 1280,
            "memory_hard_limit_mb": 2560,
            "min_system_available_memory_mb": 1024,
            "model_idle_timeout_seconds": 300,
        },
        "ai": {"context_size": 2048, "max_output_tokens": 256},
        "voice": {"cache_max_mb": 64},
        "logging": {"max_file_size_mb": 2, "backup_count": 2},
    },
}

_NAME_MAP = {
    "Ultra Lite": "ultra_lite",
    "Balanced": "balanced",
    "Enhanced": "enhanced",
    "Unsupported": "ultra_lite",
}


def normalize_profile_name(name: str) -> str:
    """Normalize profile display names (e.g. 'Ultra Lite') to config keys ('ultra_lite')."""
    return _NAME_MAP.get(name, name.strip().lower().replace(" ", "_").replace("-", "_"))


def validate_saved_hardware_report(
    report_path: Path,
    max_age_hours: float = 24.0,
) -> tuple[str | None, list[str]]:
    """Validate an existing Part 1.1 JSON report; return (profile_key, warnings)."""
    warnings: list[str] = []
    if not report_path.is_file():
        return None, ["No saved hardware audit report found; using live hardware check."]
    try:
        data = json.loads(report_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None, ["Saved hardware audit report is unreadable; using live hardware check."]

    if data.get("schema_version") != "1.0":
        return None, ["Saved hardware audit report has unsupported schema version."]

    ts_raw = data.get("timestamp")
    if isinstance(ts_raw, str):
        try:
            dt = datetime.fromisoformat(ts_raw)
            age_hours = (datetime.now(timezone.utc) - dt).total_seconds() / 3600.0
            if age_hours > max_age_hours:
                warnings.append(
                    f"Saved hardware audit report is {age_hours:.1f}h old; live RAM check applied."
                )
        except ValueError:
            warnings.append("Saved hardware audit report timestamp is invalid.")

    rec = data.get("profile_recommendation", {})
    hw_prof = rec.get("recommended_hardware_profile")
    if not isinstance(hw_prof, str):
        return None, warnings + ["Saved hardware report missing profile recommendation."]
    return normalize_profile_name(hw_prof), warnings


def resolve_hardware_profile(
    requested_profile: str,
    project_root: Path | None = None,
) -> tuple[str, str, list[str], list[str]]:
    """Resolve (recommended_hw_profile, effective_profile, warnings, constraints)."""
    warnings: list[str] = []
    constraints: list[str] = []

    sys_info = collect_system_info()
    cpu_info = collect_cpu_info(sample_interval_sec=0.05)
    mem_info = collect_memory_info()
    storage_info = collect_storage_info(project_path=project_root)

    rec = select_profile(
        system=sys_info,
        cpu=cpu_info,
        memory=mem_info,
        storage=storage_info,
    )
    hw_key = normalize_profile_name(rec.recommended_hardware_profile)
    runtime_key = normalize_profile_name(rec.recommended_runtime_profile)
    warnings.extend(rec.warnings)

    req = normalize_profile_name(requested_profile)
    if req == "auto":
        effective = runtime_key
    elif req in PROFILE_DEFAULTS:
        effective = req
        # Safety downgrade if high memory pressure is active
        if mem_info.high_memory_pressure and effective == "enhanced":
            effective = "balanced"
            constraints.append("Downgraded effective profile from enhanced to balanced due to high memory pressure.")
        elif mem_info.high_memory_pressure and effective == "balanced":
            effective = "ultra_lite"
            constraints.append("Downgraded effective profile from balanced to ultra_lite due to high memory pressure.")
    else:
        effective = "ultra_lite"
        warnings.append(f"Unknown requested profile '{requested_profile}'; falling back to ultra_lite.")

    # Clamp CPU threads constraint note
    logical = cpu_info.logical_processors or os.cpu_count() or 2
    if logical < 2:
        constraints.append("System has fewer than 2 logical CPUs; threads clamped to 1.")

    return hw_key, effective, list(dict.fromkeys(warnings)), constraints
