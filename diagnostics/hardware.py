"""Hardware information collectors for CPU, RAM, storage, and GPU."""

from __future__ import annotations

import ctypes
import json
import os
import platform
import shutil
import subprocess
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

try:
    import psutil  # type: ignore[import-untyped]
except ImportError:
    psutil = None  # type: ignore[assignment]

MIB = 1024 * 1024
GIB = 1024 * 1024 * 1024

# Project storage budget (GiB)
STORAGE_CRITICAL_MIN_GIB = 5.0
STORAGE_ADVISORY_MIN_GIB = 10.0

# High memory pressure threshold (%)
HIGH_MEMORY_PRESSURE_PERCENT = 85.0

# Windows IsProcessorFeaturePresent constants
_PF_SSE4_2_INSTRUCTIONS_AVAILABLE = 38
_PF_AVX_INSTRUCTIONS_AVAILABLE = 39
_PF_AVX2_INSTRUCTIONS_AVAILABLE = 40


@dataclass
class CPUInfo:
    """Processor capabilities, core counts, utilization, and instruction support."""

    manufacturer: str | None
    model_name: str | None
    architecture: str
    physical_cores: int | None
    logical_processors: int | None
    current_utilization_percent: float | None
    avg_utilization_percent: float | None
    current_freq_mhz: float | None
    max_freq_mhz: float | None
    avx_support: str
    avx2_support: str
    sse42_support: str
    instruction_detection_method: str

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable dictionary representation."""
        return asdict(self)


@dataclass
class MemoryInfo:
    """Physical and swap/page-file memory statistics in MiB."""

    total_mib: float | None
    available_mib: float | None
    used_mib: float | None
    usage_percent: float | None
    swap_total_mib: float | None
    swap_used_mib: float | None
    swap_percent: float | None
    high_memory_pressure: bool

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable dictionary representation."""
        return asdict(self)


@dataclass
class DriveStorageInfo:
    """Storage metrics for a single drive."""

    drive: str
    role: str
    total_gib: float | None
    used_gib: float | None
    free_gib: float | None
    free_percent: float | None
    media_type: str

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable dictionary representation."""
        return asdict(self)


@dataclass
class StorageInfo:
    """System and project drive storage assessment."""

    system_drive: str | None
    project_drive: str | None
    drives_differ: bool
    drives: list[DriveStorageInfo] = field(default_factory=list)
    project_free_gib: float | None = None
    budget_status: str = "unknown"
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable dictionary representation."""
        return asdict(self)


@dataclass
class GPUInfo:
    """Graphics adapter information."""

    name: str
    adapter_type: str
    vram_mib: float | None
    detection_status: str

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable dictionary representation."""
        return asdict(self)


def _run_powershell_json(command: str, timeout_sec: int = 5) -> Any:
    """Run a fixed, read-only PowerShell command and parse its JSON output."""
    if platform.system() != "Windows":
        return None
    try:
        proc = subprocess.run(
            [
                "powershell",
                "-NoProfile",
                "-NonInteractive",
                "-Command",
                command,
            ],
            capture_output=True,
            text=True,
            timeout=timeout_sec,
            check=False,
        )
        if proc.returncode != 0 or not proc.stdout.strip():
            return None
        return json.loads(proc.stdout.strip())
    except (subprocess.TimeoutExpired, OSError, json.JSONDecodeError):
        return None


def detect_cpu_instructions() -> tuple[str, str, str, str]:
    """Detect SSE4.2, AVX, and AVX2 support via Windows API without executing them."""
    if platform.system() != "Windows":
        return ("unknown", "unknown", "unknown", "unavailable_non_windows")
    try:
        kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
        is_present = kernel32.IsProcessorFeaturePresent
        is_present.argtypes = [ctypes.c_uint32]
        is_present.restype = ctypes.c_bool

        sse42 = "supported" if is_present(_PF_SSE4_2_INSTRUCTIONS_AVAILABLE) else "unsupported"
        avx = "supported" if is_present(_PF_AVX_INSTRUCTIONS_AVAILABLE) else "unsupported"
        avx2 = "supported" if is_present(_PF_AVX2_INSTRUCTIONS_AVAILABLE) else "unsupported"
        return (avx, avx2, sse42, "win32_IsProcessorFeaturePresent")
    except (AttributeError, OSError):
        return ("unknown", "unknown", "unknown", "detection_failed")


def collect_cpu_info(sample_interval_sec: float = 0.25) -> CPUInfo:
    """Collect CPU model, core counts, utilization, frequency, and instructions."""
    arch = platform.machine() or os.environ.get("PROCESSOR_ARCHITECTURE") or "unknown"
    manufacturer: str | None = None
    model_name: str | None = platform.processor() or None

    # Query Windows CIM for accurate processor name & manufacturer
    cim_cpu = _run_powershell_json(
        "Get-CimInstance Win32_Processor | Select-Object -First 1 "
        "Name, Manufacturer, NumberOfCores, NumberOfLogicalProcessors, MaxClockSpeed "
        "| ConvertTo-Json -Compress"
    )
    cim_cores: int | None = None
    cim_logical: int | None = None
    cim_max_mhz: float | None = None
    if isinstance(cim_cpu, dict):
        if cim_cpu.get("Name"):
            model_name = str(cim_cpu["Name"]).strip()
        if cim_cpu.get("Manufacturer"):
            manufacturer = str(cim_cpu["Manufacturer"]).strip()
        if cim_cpu.get("NumberOfCores"):
            cim_cores = int(cim_cpu["NumberOfCores"])
        if cim_cpu.get("NumberOfLogicalProcessors"):
            cim_logical = int(cim_cpu["NumberOfLogicalProcessors"])
        if cim_cpu.get("MaxClockSpeed"):
            cim_max_mhz = float(cim_cpu["MaxClockSpeed"])

    physical_cores: int | None = cim_cores
    logical_processors: int | None = cim_logical or os.cpu_count()
    current_util: float | None = None
    avg_util: float | None = None
    current_freq: float | None = None
    max_freq: float | None = cim_max_mhz

    if psutil is not None:
        try:
            phys = psutil.cpu_count(logical=False)
            if phys is not None:
                physical_cores = phys
            logi = psutil.cpu_count(logical=True)
            if logi is not None:
                logical_processors = logi
            current_util = float(psutil.cpu_percent(interval=sample_interval_sec))
            avg_util = current_util
            freq = psutil.cpu_freq()
            if freq is not None:
                current_freq = round(float(freq.current), 1) if freq.current else None
                if freq.max:
                    max_freq = round(float(freq.max), 1)
        except (OSError, RuntimeError):
            pass

    avx, avx2, sse42, method = detect_cpu_instructions()

    return CPUInfo(
        manufacturer=manufacturer,
        model_name=model_name,
        architecture=arch,
        physical_cores=physical_cores,
        logical_processors=logical_processors,
        current_utilization_percent=current_util,
        avg_utilization_percent=avg_util,
        current_freq_mhz=current_freq,
        max_freq_mhz=max_freq,
        avx_support=avx,
        avx2_support=avx2,
        sse42_support=sse42,
        instruction_detection_method=method,
    )


class _MEMORYSTATUSEX(ctypes.Structure):
    _fields_ = [
        ("dwLength", ctypes.c_uint32),
        ("dwMemoryLoad", ctypes.c_uint32),
        ("ullTotalPhys", ctypes.c_uint64),
        ("ullAvailPhys", ctypes.c_uint64),
        ("ullTotalPageFile", ctypes.c_uint64),
        ("ullAvailPageFile", ctypes.c_uint64),
        ("ullTotalVirtual", ctypes.c_uint64),
        ("ullAvailVirtual", ctypes.c_uint64),
        ("ullAvailExtendedVirtual", ctypes.c_uint64),
    ]


def collect_memory_info() -> MemoryInfo:
    """Collect physical RAM and swap/page-file statistics in MiB."""
    if psutil is not None:
        try:
            vm = psutil.virtual_memory()
            sm = psutil.swap_memory()
            total_mib = round(vm.total / MIB, 1)
            avail_mib = round(vm.available / MIB, 1)
            used_mib = round(vm.used / MIB, 1)
            usage_pct = round(float(vm.percent), 1)
            swap_total = round(sm.total / MIB, 1) if sm.total else 0.0
            swap_used = round(sm.used / MIB, 1) if sm.total else 0.0
            swap_pct = round(float(sm.percent), 1) if sm.total else 0.0
            return MemoryInfo(
                total_mib=total_mib,
                available_mib=avail_mib,
                used_mib=used_mib,
                usage_percent=usage_pct,
                swap_total_mib=swap_total,
                swap_used_mib=swap_used,
                swap_percent=swap_pct,
                high_memory_pressure=usage_pct >= HIGH_MEMORY_PRESSURE_PERCENT,
            )
        except (OSError, RuntimeError):
            pass

    # Fallback to Windows GlobalMemoryStatusEx
    if platform.system() == "Windows":
        try:
            stat = _MEMORYSTATUSEX()
            stat.dwLength = ctypes.sizeof(_MEMORYSTATUSEX)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat)):  # type: ignore[attr-defined]
                total_mib = round(stat.ullTotalPhys / MIB, 1)
                avail_mib = round(stat.ullAvailPhys / MIB, 1)
                used_mib = round((stat.ullTotalPhys - stat.ullAvailPhys) / MIB, 1)
                usage_pct = round(float(stat.dwMemoryLoad), 1)
                return MemoryInfo(
                    total_mib=total_mib,
                    available_mib=avail_mib,
                    used_mib=used_mib,
                    usage_percent=usage_pct,
                    swap_total_mib=None,
                    swap_used_mib=None,
                    swap_percent=None,
                    high_memory_pressure=usage_pct >= HIGH_MEMORY_PRESSURE_PERCENT,
                )
        except (AttributeError, OSError):
            pass

    return MemoryInfo(
        total_mib=None,
        available_mib=None,
        used_mib=None,
        usage_percent=None,
        swap_total_mib=None,
        swap_used_mib=None,
        swap_percent=None,
        high_memory_pressure=False,
    )


def _get_drive_media_types() -> dict[str, str]:
    """Best-effort mapping of drive letter (e.g. 'C:') to media type (SSD/HDD)."""
    result: dict[str, str] = {}
    data = _run_powershell_json(
        "Get-Partition | Where-Object { $_.DriveLetter } | ForEach-Object { "
        "$d = Get-Disk -Number $_.DiskNumber -ErrorAction SilentlyContinue; "
        "$pd = Get-PhysicalDisk -ErrorAction SilentlyContinue | Where-Object { $_.DeviceId -eq $_.DiskNumber } | Select-Object -First 1; "
        "[PSCustomObject]@{ Drive = ($_.DriveLetter + ':'); MediaType = if ($pd) { $pd.MediaType } else { 'Unknown' } } "
        "} | ConvertTo-Json -Compress"
    )
    items = data if isinstance(data, list) else ([data] if isinstance(data, dict) else [])
    for item in items:
        if isinstance(item, dict) and item.get("Drive"):
            mtype = str(item.get("MediaType") or "Unknown").upper()
            if mtype in {"SSD", "HDD"}:
                result[str(item["Drive"]).upper()] = mtype
            else:
                result[str(item["Drive"]).upper()] = "unknown"
    return result


def collect_storage_info(project_path: Path | None = None) -> StorageInfo:
    """Collect storage metrics for the Windows system drive and project drive."""
    target_path = project_path or Path.cwd()
    sys_drive_raw = os.environ.get("SystemDrive")
    sys_drive = sys_drive_raw.upper() if sys_drive_raw else None
    proj_drive = target_path.drive.upper() if target_path.drive else None
    drives_differ = bool(sys_drive and proj_drive and sys_drive != proj_drive)

    media_types = _get_drive_media_types()
    drives: list[DriveStorageInfo] = []
    warnings: list[str] = []

    seen: list[tuple[str, str, Path]] = []
    if proj_drive:
        seen.append((proj_drive, "project", Path(f"{proj_drive}\\")))
    else:
        seen.append((str(target_path.anchor or "/"), "project", target_path))

    if sys_drive and sys_drive != proj_drive:
        seen.append((sys_drive, "system", Path(f"{sys_drive}\\")))

    project_free_gib: float | None = None
    for drive_label, role, path_obj in seen:
        try:
            usage = shutil.disk_usage(path_obj)
            total_gib = round(usage.total / GIB, 2)
            used_gib = round(usage.used / GIB, 2)
            free_gib = round(usage.free / GIB, 2)
            free_pct = round((usage.free / usage.total) * 100.0, 1) if usage.total else None
            if role == "project":
                project_free_gib = free_gib
            drives.append(
                DriveStorageInfo(
                    drive=drive_label,
                    role=role,
                    total_gib=total_gib,
                    used_gib=used_gib,
                    free_gib=free_gib,
                    free_percent=free_pct,
                    media_type=media_types.get(drive_label, "unknown"),
                )
            )
        except OSError:
            drives.append(
                DriveStorageInfo(
                    drive=drive_label,
                    role=role,
                    total_gib=None,
                    used_gib=None,
                    free_gib=None,
                    free_percent=None,
                    media_type="unknown",
                )
            )

    if drives_differ:
        warnings.append(
            f"Project drive ({proj_drive}) differs from Windows system drive ({sys_drive})."
        )

    budget_status = "unknown"
    if project_free_gib is not None:
        if project_free_gib < STORAGE_CRITICAL_MIN_GIB:
            budget_status = "critical"
            warnings.append(
                f"Critical: Only {project_free_gib:.2f} GiB free on project drive; "
                f"minimum {STORAGE_CRITICAL_MIN_GIB:.0f} GiB recommended."
            )
        elif project_free_gib < STORAGE_ADVISORY_MIN_GIB:
            budget_status = "advisory"
            warnings.append(
                f"Advisory: {project_free_gib:.2f} GiB free on project drive; "
                f"{STORAGE_ADVISORY_MIN_GIB:.0f} GiB recommended for comfortable model storage."
            )
        else:
            budget_status = "ok"

    return StorageInfo(
        system_drive=sys_drive,
        project_drive=proj_drive,
        drives_differ=drives_differ,
        drives=drives,
        project_free_gib=project_free_gib,
        budget_status=budget_status,
        warnings=warnings,
    )


def _classify_gpu(name: str) -> str:
    """Conservatively classify a GPU adapter as integrated, dedicated, or unknown."""
    lower = name.lower()
    if any(k in lower for k in ("nvidia", "geforce", "rtx", "gtx", "quadro", "radeon rx")):
        return "dedicated"
    if any(k in lower for k in ("uhd graphics", "iris", "hd graphics", "vega", "radeon(tm) graphics")):
        return "integrated"
    return "unknown"


def collect_gpu_info() -> list[GPUInfo]:
    """Detect available graphics adapters without requiring vendor-specific tools."""
    data = _run_powershell_json(
        "Get-CimInstance Win32_VideoController | "
        "Select-Object Name, AdapterRAM | ConvertTo-Json -Compress"
    )
    if data is None:
        return [
            GPUInfo(
                name="unknown",
                adapter_type="unknown",
                vram_mib=None,
                detection_status="unavailable",
            )
        ]

    items = data if isinstance(data, list) else [data]
    gpus: list[GPUInfo] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        name = str(item.get("Name") or "unknown").strip()
        raw_ram = item.get("AdapterRAM")
        vram_mib: float | None = None
        if isinstance(raw_ram, (int, float)) and raw_ram > 0:
            vram_mib = round(float(raw_ram) / MIB, 1)
        gpus.append(
            GPUInfo(
                name=name,
                adapter_type=_classify_gpu(name),
                vram_mib=vram_mib,
                detection_status="detected",
            )
        )

    if not gpus:
        return [
            GPUInfo(
                name="unknown",
                adapter_type="unknown",
                vram_mib=None,
                detection_status="unavailable",
            )
        ]
    return gpus
