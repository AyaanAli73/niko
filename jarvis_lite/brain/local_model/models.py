"""Typed data contracts for local model manifest, lifecycle, runtime, and inference."""

from __future__ import annotations

import threading
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class ModelLifecycleState(str, Enum):
    DISABLED = "DISABLED"
    ASSETS_MISSING = "ASSETS_MISSING"
    ASSETS_INVALID = "ASSETS_INVALID"
    UNLOADED = "UNLOADED"
    LOADING = "LOADING"
    READY = "READY"
    GENERATING = "GENERATING"
    CANCELLING = "CANCELLING"
    UNLOADING = "UNLOADING"
    RESOURCE_BLOCKED = "RESOURCE_BLOCKED"
    FAILED = "FAILED"
    STOPPED = "STOPPED"


class GenerationMode(str, Enum):
    SMOKE_TEST = "SMOKE_TEST"
    CHAT_PREVIEW = "CHAT_PREVIEW"
    INTENT_PREVIEW = "INTENT_PREVIEW"


@dataclass(frozen=True)
class ModelManifest:
    """Trusted pinned provenance manifest describing approved offline model & runtime assets."""

    schema_version: int
    model_id: str
    display_name: str
    repository: str
    repository_url: str
    revision: str
    filename: str
    relative_path: str
    download_url: str
    architecture: str
    quantization: str
    expected_size_bytes: int
    sha256: str
    license: str
    license_url: str
    license_path: str
    runtime_id: str
    runtime_version: str
    runtime_release_url: str
    runtime_archive_name: str
    runtime_download_url: str
    runtime_archive_size_bytes: int
    runtime_archive_sha256: str
    runtime_directory: str
    executable_name: str
    runtime_license: str
    estimated_ram_mb: int = 720
    estimated_extracted_runtime_mb: int = 95
    free_disk_reserve_mb: int = 1024

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class LocalAssetReceipt:
    """Observed local verification record stored separately from the trusted manifest."""

    schema_version: int
    model_id: str
    model_path: str
    model_size_bytes: int
    model_sha256: str
    runtime_version: str
    executable_path: str
    executable_sha256: str
    required_dlls: dict[str, str]
    verified_at: str = field(default_factory=utc_now_iso)
    source_type: str = "verified_local"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class AssetVerificationReport:
    """Integrity and path-security verification summary for model and runtime assets."""

    model_present: bool
    model_verified: bool
    runtime_present: bool
    runtime_verified: bool
    license_present: bool
    model_size_bytes: int | None = None
    model_sha256: str | None = None
    executable_path: str | None = None
    executable_sha256: str | None = None
    dll_files: tuple[str, ...] = ()
    error_code: str | None = None
    issues: tuple[str, ...] = ()
    verified_at: str = field(default_factory=utc_now_iso)

    @property
    def all_verified(self) -> bool:
        return self.model_present and self.model_verified and self.runtime_present and self.runtime_verified

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["all_verified"] = self.all_verified
        d["dll_files"] = list(self.dll_files)
        d["issues"] = list(self.issues)
        return d


@dataclass(frozen=True)
class CpuCompatibilityReport:
    """Hardware compatibility probe outcome using existing Phase 01 CPU/OS diagnostics."""

    compatible: bool
    os_name: str
    os_architecture: str
    physical_cores: int | None
    logical_processors: int
    sse42_supported: bool
    avx_supported: bool
    avx2_supported: bool
    recommended_runtime_variant: str
    total_ram_mb: float | None
    available_ram_mb: float | None
    free_disk_gb: float | None
    warnings: tuple[str, ...] = ()
    issues: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["warnings"] = list(self.warnings)
        d["issues"] = list(self.issues)
        return d


@dataclass(frozen=True)
class RuntimeInspection:
    """Discovered local llama.cpp executable, DLLs, and supported CLI flags."""

    found: bool
    executable_path: str | None = None
    runtime_directory: str | None = None
    dll_files: tuple[str, ...] = ()
    missing_dlls: tuple[str, ...] = ()
    supported_flags: tuple[str, ...] = ()
    version_output: str = ""
    error_code: str | None = None
    issues: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["dll_files"] = list(self.dll_files)
        d["missing_dlls"] = list(self.missing_dlls)
        d["supported_flags"] = list(self.supported_flags)
        d["issues"] = list(self.issues)
        return d


@dataclass(frozen=True)
class CpuProfileSettings:
    """Effective bounded CPU inference profile derived from hardware & config."""

    profile_name: str
    context_tokens: int
    threads: int
    max_output_tokens: int
    parallel_slots: int = 1
    gpu_layers: int = 0
    idle_unload_seconds: int = 120
    estimated_ram_mb: int = 720

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class InferenceRequest:
    """Typed, strictly bounded inference request contract."""

    input_text: str
    generation_mode: GenerationMode = GenerationMode.CHAT_PREVIEW
    locale_hint: str = "hinglish"
    maximum_output_tokens: int | None = None
    temperature: float | None = None
    top_p: float | None = None
    seed: int | None = None
    deadline: float | None = None
    cancellation_token: threading.Event | None = None
    request_id: str = field(default_factory=lambda: str(uuid.uuid4()))


@dataclass(frozen=True)
class InferenceResult:
    """Canonical untrusted preview result produced by local llama.cpp inference."""

    request_id: str
    model_id: str
    runtime_id: str
    status: str  # OK, DISABLED, CANCELLED, FAILED, RESOURCE_BLOCKED, INVALID_ARGUMENT
    generated_text: str = ""
    finish_reason: str | None = None
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    cold_start_duration_ms: float | None = None
    inference_duration_ms: float = 0.0
    tokens_per_second: float | None = None
    resource_observations: dict[str, Any] = field(default_factory=dict)
    truncated: bool = False
    warnings: tuple[str, ...] = ()
    error_code: str | None = None
    message: str = ""
    tool_execution_performed: bool = False
    untrusted_preview: bool = True

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["warnings"] = list(self.warnings)
        d["tool_execution_performed"] = False
        d["untrusted_preview"] = True
        return d
