"""JSON and human-readable diagnostic report generation and safe local storage."""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SCHEMA_VERSION = "1.0"
_USER_PATH_RE = re.compile(r"([A-Za-z]:\\Users\\)([^\\/:*?\"<>|\s]+)", re.IGNORECASE)


def sanitize_text(text: str) -> str:
    """Redact local Windows usernames from path strings for report privacy."""
    return _USER_PATH_RE.sub(r"\1<user>", text)


def _sanitize_obj(obj: Any) -> Any:
    """Recursively sanitize strings inside dicts/lists."""
    if isinstance(obj, str):
        return sanitize_text(obj)
    if isinstance(obj, list):
        return [_sanitize_obj(item) for item in obj]
    if isinstance(obj, dict):
        return {k: _sanitize_obj(v) for k, v in obj.items()}
    return obj


@dataclass
class HardwareAuditReport:
    """Top-level structured hardware audit report."""

    timestamp: str
    audit_status: str
    scenario: str
    system: dict[str, Any]
    cpu: dict[str, Any]
    memory: dict[str, Any]
    storage: dict[str, Any]
    graphics: list[dict[str, Any]]
    audio: dict[str, Any]
    prerequisites: dict[str, Any]
    baseline: dict[str, Any]
    compatibility: dict[str, Any]
    profile_recommendation: dict[str, Any]
    warnings: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    schema_version: str = SCHEMA_VERSION
    project: str = "JARVIS Lite"
    phase: str = "01"
    part: str = "1.1"

    def to_dict(self) -> dict[str, Any]:
        """Return a privacy-sanitized, JSON-serializable dictionary."""
        raw = asdict(self)
        return _sanitize_obj(raw)

    def to_json(self, indent: int = 2) -> str:
        """Serialize the report to a formatted JSON string."""
        return json.dumps(self.to_dict(), indent=indent, ensure_ascii=False)


def utc_iso_timestamp() -> str:
    """Return current UTC timestamp in ISO-8601 format."""
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def build_unique_report_paths(
    output_dir: Path,
    now: datetime | None = None,
) -> tuple[Path, Path]:
    """Build non-colliding .json and .txt report paths under output_dir."""
    dt = now or datetime.now()
    stem = f"hardware_report_{dt.strftime('%Y%m%d_%H%M%S')}"
    json_path = output_dir / f"{stem}.json"
    txt_path = output_dir / f"{stem}.txt"

    counter = 1
    while json_path.exists() or txt_path.exists():
        json_path = output_dir / f"{stem}_{counter}.json"
        txt_path = output_dir / f"{stem}_{counter}.txt"
        counter += 1

    return json_path, txt_path


def format_text_report(report: HardwareAuditReport) -> str:
    """Render a clean, plain-text human-readable diagnostic report."""
    data = report.to_dict()
    sys_info = data.get("system", {})
    cpu = data.get("cpu", {})
    mem = data.get("memory", {})
    storage = data.get("storage", {})
    gpus = data.get("graphics", [])
    audio = data.get("audio", {})
    prereqs = data.get("prerequisites", {})
    baseline = data.get("baseline", {})
    compat = data.get("compatibility", {})
    prof = data.get("profile_recommendation", {})

    lines: list[str] = [
        "==============================================",
        "       JARVIS LITE - HARDWARE AUDIT",
        f"        Phase {data['phase']} | Part {data['part']} | v0.1",
        "==============================================",
        f"Timestamp : {data['timestamp']}",
        f"Scenario  : {data['scenario']}",
        f"Status    : {data['audit_status']}",
        "",
        "[01] Operating System",
        f"  OS               : {sys_info.get('os_name')} {sys_info.get('windows_version') or ''}".rstrip(),
        f"  Edition          : {sys_info.get('windows_edition') or 'unknown'}",
        f"  Build            : {sys_info.get('windows_build') or 'unknown'}",
        f"  OS Architecture  : {sys_info.get('os_architecture')}",
        f"  Python           : {sys_info.get('python_version')} ({sys_info.get('python_architecture')})",
        f"  x64 Runtime      : {'PASS' if sys_info.get('supports_x64_runtime') else 'FAILED'}",
        "",
        "[02] Processor Information",
        f"  Model            : {cpu.get('model_name') or 'unknown'}",
        f"  Cores / Threads  : {cpu.get('physical_cores') or 'unknown'} / {cpu.get('logical_processors') or 'unknown'}",
        f"  AVX / AVX2 / SSE : {cpu.get('avx_support')} / {cpu.get('avx2_support')} / {cpu.get('sse42_support')}",
        "",
        "[03] Memory Information",
        f"  Total RAM (MiB)  : {mem.get('total_mib') if mem.get('total_mib') is not None else 'unknown'}",
        f"  Avail RAM (MiB)  : {mem.get('available_mib') if mem.get('available_mib') is not None else 'unknown'}",
        f"  Usage (%)        : {mem.get('usage_percent') if mem.get('usage_percent') is not None else 'unknown'}",
        f"  Memory Pressure  : {'HIGH' if mem.get('high_memory_pressure') else 'NORMAL'}",
        "",
        "[04] Storage Information",
        f"  Project Drive    : {storage.get('project_drive') or 'unknown'} (Free: {storage.get('project_free_gib') or 'unknown'} GiB)",
        f"  System Drive     : {storage.get('system_drive') or 'unknown'}",
        f"  Budget Status    : {storage.get('budget_status')}",
        "",
        "[05] Graphics Information",
    ]
    for idx, g in enumerate(gpus, start=1):
        lines.append(
            f"  Adapter {idx}        : {g.get('name')} ({g.get('adapter_type')}, VRAM: {g.get('vram_mib') or 'unknown'} MiB)"
        )

    lines.extend(
        [
            "",
            "[06] Audio Devices",
            f"  Enumeration      : {audio.get('enumeration_status')}",
            f"  Capture Devices  : {len(audio.get('capture_devices', []))}",
            f"  Playback Devices : {len(audio.get('playback_devices', []))}",
            f"  Verification     : {audio.get('verification_status')}",
            "",
            "[07] Development Prerequisites",
        ]
    )
    for item in prereqs.get("items", []):
        lines.append(
            f"  {item.get('name'):<18}: {item.get('status')} ({item.get('version') or '-'})"
        )

    lines.extend(
        [
            "",
            "[08] Performance Baseline",
            f"  Duration (s)     : {baseline.get('duration_seconds')} ({baseline.get('sample_count')} samples)",
            f"  Avg / Peak CPU % : {baseline.get('avg_cpu_percent')} / {baseline.get('peak_cpu_percent')}",
            f"  Avg / Min RAM MiB: {baseline.get('avg_available_ram_mib')} / {baseline.get('min_available_ram_mib')}",
            "",
            "[09] Compatibility Assessment",
            f"  Overall          : {compat.get('overall_status')}",
            "",
            "[10] Recommended Performance Profile",
            f"  Hardware Profile : {prof.get('recommended_hardware_profile')}",
            f"  Runtime Profile  : {prof.get('recommended_runtime_profile')}",
            f"  CPU Threads      : {prof.get('recommended_cpu_threads')}",
            f"  Explanation      : {prof.get('explanation')}",
        ]
    )

    if data.get("warnings"):
        lines.append("")
        lines.append("Warnings:")
        for w in data["warnings"]:
            lines.append(f"  - {w}")

    if data.get("errors"):
        lines.append("")
        lines.append("Errors:")
        for e in data["errors"]:
            lines.append(f"  - {e}")

    lines.append("==============================================")
    return "\n".join(lines) + "\n"


def save_report_files(
    report: HardwareAuditReport,
    output_dir: Path,
) -> tuple[Path, Path]:
    """Save JSON and text reports to output_dir without overwriting existing files."""
    output_dir.mkdir(parents=True, exist_ok=True)
    json_path, txt_path = build_unique_report_paths(output_dir)
    json_path.write_text(report.to_json(), encoding="utf-8")
    txt_path.write_text(format_text_report(report), encoding="utf-8")
    return json_path, txt_path
