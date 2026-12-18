"""Deterministic, rule-based performance profile recommendation engine."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

from diagnostics.baseline import BaselineMetrics
from diagnostics.hardware import CPUInfo, MemoryInfo, StorageInfo
from diagnostics.system_info import SystemInfo


@dataclass(frozen=True)
class ProfileThresholds:
    """Centralized engineering default thresholds (MiB / GiB / threads)."""

    # Ultra Lite: ~4 GiB total RAM
    ultra_lite_min_total_ram_mib: float = 3500.0
    # Balanced: ~8 GiB total RAM, >= 4 logical threads, >= 3.0 GiB available RAM
    balanced_min_total_ram_mib: float = 7500.0
    balanced_min_avail_ram_mib: float = 3072.0
    balanced_min_threads: int = 4
    # Enhanced: ~16 GiB total RAM, >= 4 logical threads, >= 6.0 GiB available RAM
    enhanced_min_total_ram_mib: float = 15000.0
    enhanced_min_avail_ram_mib: float = 6144.0
    enhanced_min_threads: int = 4
    # Storage budget
    min_storage_gib: float = 5.0


DEFAULT_THRESHOLDS = ProfileThresholds()


@dataclass
class ProfileRecommendation:
    """Deterministic hardware and runtime profile recommendation."""

    recommended_hardware_profile: str  # "Ultra Lite", "Balanced", "Enhanced", "Unsupported"
    recommended_runtime_profile: str
    eligibility_status: str  # "eligible", "limited", "incompatible"
    explanation: str
    warnings: list[str] = field(default_factory=list)
    suggested_model_config: dict[str, Any] = field(default_factory=dict)
    recommended_cpu_threads: int = 2
    benchmarks_required: bool = True

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable dictionary representation."""
        return asdict(self)


def _model_config_for_profile(profile: str) -> dict[str, Any]:
    """Return suggested future model configuration for a given profile."""
    if profile == "Enhanced":
        return {
            "llm": "Qwen2.5-0.5B-Instruct Q4 GGUF (1.5B optional after benchmarks)",
            "stt": "whisper.cpp multilingual tiny",
            "tts": "Kokoro 82M ONNX",
            "routing": "rules_first_with_warm_llm",
            "max_heavy_workers": 2,
        }
    if profile == "Balanced":
        return {
            "llm": "Qwen2.5-0.5B-Instruct Q4 GGUF",
            "stt": "whisper.cpp multilingual tiny",
            "tts": "Kokoro 82M ONNX",
            "routing": "rules_first_sequential_workers",
            "max_heavy_workers": 1,
        }
    if profile == "Ultra Lite":
        return {
            "llm": "disabled_by_default (rules_primary)",
            "stt": "Vosk small or whisper.cpp tiny (push-to-talk)",
            "tts": "Windows SAPI or Piper fallback",
            "routing": "rules_primary",
            "max_heavy_workers": 1,
        }
    return {
        "llm": "unsupported",
        "stt": "unsupported",
        "tts": "unsupported",
        "routing": "none",
        "max_heavy_workers": 0,
    }


def select_profile(
    system: SystemInfo,
    cpu: CPUInfo,
    memory: MemoryInfo,
    storage: StorageInfo,
    baseline: BaselineMetrics | None = None,
    thresholds: ProfileThresholds = DEFAULT_THRESHOLDS,
) -> ProfileRecommendation:
    """Select a conservative JARVIS Lite performance profile deterministically."""
    warnings: list[str] = list(storage.warnings)

    if not system.supports_x64_runtime:
        return ProfileRecommendation(
            recommended_hardware_profile="Unsupported",
            recommended_runtime_profile="Unsupported",
            eligibility_status="incompatible",
            explanation=(
                "System does not meet the Windows 10/11 x64 runtime requirement. "
                + " ".join(system.compatibility_notes)
            ).strip(),
            warnings=warnings,
            suggested_model_config=_model_config_for_profile("Unsupported"),
            recommended_cpu_threads=1,
            benchmarks_required=True,
        )

    if cpu.avx_support == "unknown" or cpu.avx2_support == "unknown":
        warnings.append(
            "CPU AVX/AVX2 instruction support is unknown; verify compatible CPU binaries before loading local models."
        )
    elif cpu.avx_support == "unsupported":
        warnings.append(
            "CPU does not report AVX support; local LLM/STT binaries may require non-AVX builds or fail to run."
        )

    total_ram = memory.total_mib
    avail_ram = (
        baseline.min_available_ram_mib
        if baseline and baseline.min_available_ram_mib is not None
        else memory.available_mib
    )
    threads = cpu.logical_processors or 1
    high_pressure = memory.high_memory_pressure or (
        baseline is not None and baseline.memory_pressure == "high"
    )

    if total_ram is None or avail_ram is None:
        warnings.append("RAM metrics unavailable; defaulting conservatively to Ultra Lite.")
        return ProfileRecommendation(
            recommended_hardware_profile="Ultra Lite",
            recommended_runtime_profile="Ultra Lite",
            eligibility_status="limited",
            explanation="Memory metrics could not be measured reliably; Ultra Lite selected conservatively.",
            warnings=warnings,
            suggested_model_config=_model_config_for_profile("Ultra Lite"),
            recommended_cpu_threads=min(2, threads),
            benchmarks_required=True,
        )

    # Determine hardware tier
    if (
        total_ram >= thresholds.enhanced_min_total_ram_mib
        and threads >= thresholds.enhanced_min_threads
        and avail_ram >= thresholds.enhanced_min_avail_ram_mib
    ):
        hw_profile = "Enhanced"
        explanation = (
            f"Detected {total_ram / 1024:.1f} GiB total RAM, {avail_ram / 1024:.1f} GiB available RAM, "
            f"and {threads} logical CPU threads."
        )
    elif (
        total_ram >= thresholds.balanced_min_total_ram_mib
        and threads >= thresholds.balanced_min_threads
        and avail_ram >= thresholds.balanced_min_avail_ram_mib
    ):
        hw_profile = "Balanced"
        explanation = (
            f"Detected {total_ram / 1024:.1f} GiB total RAM, {avail_ram / 1024:.1f} GiB available RAM, "
            f"and {threads} logical CPU threads."
        )
    else:
        hw_profile = "Ultra Lite"
        explanation = (
            f"Detected {total_ram / 1024:.1f} GiB total RAM, {avail_ram / 1024:.1f} GiB available RAM, "
            f"and {threads} logical CPU threads; Ultra Lite is recommended."
        )

    runtime_profile = hw_profile
    if high_pressure:
        warnings.append(
            "High memory pressure detected; temporarily downgrading runtime profile."
        )
        if hw_profile == "Enhanced":
            runtime_profile = "Balanced"
        elif hw_profile == "Balanced":
            runtime_profile = "Ultra Lite"

    rec_threads = 2 if runtime_profile == "Ultra Lite" else min(4, max(2, threads // 2))
    eligibility = "eligible" if hw_profile in {"Balanced", "Enhanced"} else "limited"

    return ProfileRecommendation(
        recommended_hardware_profile=hw_profile,
        recommended_runtime_profile=runtime_profile,
        eligibility_status=eligibility,
        explanation=explanation,
        warnings=warnings,
        suggested_model_config=_model_config_for_profile(runtime_profile),
        recommended_cpu_threads=rec_threads,
        benchmarks_required=True,
    )
