"""System information handlers reusing existing diagnostics and resource services."""

from __future__ import annotations

import platform

from diagnostics.hardware import (
    collect_cpu_info,
    collect_gpu_info,
    collect_memory_info,
    collect_storage_info,
)
from diagnostics.system_info import collect_system_info
from jarvis_lite.commands.models import (
    CommandContext,
    CommandResult,
    CommandResultStatus,
    ParsedCommand,
)
from jarvis_lite.core.health import run_health_check
from jarvis_lite.core.resource_budget import ResourceBudgetManager, take_resource_snapshot


def handle_status(context: CommandContext, _parsed: ParsedCommand) -> CommandResult:
    health = run_health_check(config_manager=context.config_manager)
    status_enum = (
        CommandResultStatus.SUCCESS
        if health.overall_status == "HEALTHY"
        else (
            CommandResultStatus.WARNING
            if health.foundation_ready
            else CommandResultStatus.FAILED
        )
    )
    msg = (
        f"Foundation Status: {health.overall_status} (Ready: {health.foundation_ready}) | "
        f"Python: {platform.python_version()} | "
        f"Profile: {health.effective_profile} | "
        f"Config: {health.configuration_status}"
    )
    return CommandResult(
        request_id=context.request.request_id,
        command_id="system.status",
        status=status_enum,
        message=msg,
        data=health.to_dict(),
        warnings=list(health.warnings),
    )


def handle_hardware(context: CommandContext, _parsed: ParsedCommand) -> CommandResult:
    sys_info = collect_system_info()
    cpu_info = collect_cpu_info(sample_interval_sec=0.05)
    mem_info = collect_memory_info()
    storage_info = collect_storage_info()
    gpus = collect_gpu_info()

    total_gib = round(mem_info.total_mib / 1024.0, 2) if mem_info.total_mib is not None else None
    gpu_names = ", ".join(g.name for g in gpus)
    msg = (
        f"OS: {sys_info.os_name} {sys_info.windows_version or ''} ({sys_info.os_architecture}) | "
        f"CPU: {cpu_info.model_name or 'unknown'} ({cpu_info.physical_cores}C/{cpu_info.logical_processors}T) | "
        f"RAM: {total_gib} GiB | "
        f"Free Storage ({storage_info.project_drive}): {storage_info.project_free_gib} GiB | "
        f"GPU: {gpu_names}"
    )
    return CommandResult(
        request_id=context.request.request_id,
        command_id="system.hardware",
        status=CommandResultStatus.SUCCESS,
        message=msg,
        data={
            "system": sys_info.to_dict(),
            "cpu": cpu_info.to_dict(),
            "memory": mem_info.to_dict(),
            "storage": storage_info.to_dict(),
            "graphics": [g.to_dict() for g in gpus],
        },
    )


def handle_ram(context: CommandContext, _parsed: ParsedCommand) -> CommandResult:
    mem = collect_memory_info()
    if mem.total_mib is None or mem.available_mib is None:
        return CommandResult(
            request_id=context.request.request_id,
            command_id="system.memory",
            status=CommandResultStatus.WARNING,
            message="Memory information is currently unavailable.",
            data=mem.to_dict(),
        )
    total_gib = round(mem.total_mib / 1024.0, 2)
    avail_gib = round(mem.available_mib / 1024.0, 2)
    used_gib = round(mem.used_mib / 1024.0, 2) if mem.used_mib is not None else None
    pressure = "HIGH" if mem.high_memory_pressure else "NORMAL"
    msg = (
        f"RAM: {avail_gib} GiB available of {total_gib} GiB total "
        f"({used_gib} GiB used, {mem.usage_percent}% usage, pressure: {pressure})."
    )
    return CommandResult(
        request_id=context.request.request_id,
        command_id="system.memory",
        status=CommandResultStatus.WARNING if mem.high_memory_pressure else CommandResultStatus.SUCCESS,
        message=msg,
        data={
            "total_gib": total_gib,
            "available_gib": avail_gib,
            "used_gib": used_gib,
            "total_mib": mem.total_mib,
            "available_mib": mem.available_mib,
            "usage_percent": mem.usage_percent,
            "high_memory_pressure": mem.high_memory_pressure,
        },
    )


def handle_cpu(context: CommandContext, _parsed: ParsedCommand) -> CommandResult:
    cpu = collect_cpu_info(sample_interval_sec=0.1)
    util_str = (
        f"{cpu.current_utilization_percent}%"
        if cpu.current_utilization_percent is not None
        else "unknown"
    )
    freq_str = f"{cpu.current_freq_mhz} MHz" if cpu.current_freq_mhz is not None else "unknown"
    msg = (
        f"CPU: {cpu.model_name or 'unknown'} | "
        f"Cores: {cpu.physical_cores or 'unknown'} physical / {cpu.logical_processors or 'unknown'} logical | "
        f"Utilization: {util_str} | Freq: {freq_str}"
    )
    return CommandResult(
        request_id=context.request.request_id,
        command_id="system.cpu",
        status=CommandResultStatus.SUCCESS,
        message=msg,
        data=cpu.to_dict(),
    )


def handle_storage(context: CommandContext, _parsed: ParsedCommand) -> CommandResult:
    storage = collect_storage_info()
    parts = [
        f"{d.drive} ({d.role}): {d.free_gib} GiB free / {d.total_gib} GiB ({d.free_percent}% free, {d.media_type})"
        for d in storage.drives
    ]
    status = (
        CommandResultStatus.WARNING
        if storage.budget_status in {"advisory", "critical"}
        else CommandResultStatus.SUCCESS
    )
    return CommandResult(
        request_id=context.request.request_id,
        command_id="system.storage",
        status=status,
        message="Storage: " + "; ".join(parts) + f" | Budget status: {storage.budget_status}.",
        data=storage.to_dict(),
        warnings=list(storage.warnings),
    )


def handle_resources(context: CommandContext, _parsed: ParsedCommand) -> CommandResult:
    cfg = context.config_manager.get_config()
    snap = take_resource_snapshot()
    mgr = ResourceBudgetManager(cfg.performance)
    eff_threads = mgr.resolve_effective_threads(logical_cpus=snap.logical_cpus)
    msg = (
        f"Measured: Avail RAM={snap.system_available_ram_mb} MiB, Process RSS={snap.process_rss_mb} MiB, "
        f"CPU={snap.cpu_percent}%, Free Disk={snap.disk_free_gb} GiB | "
        f"Configured Budgets: Soft={cfg.performance.memory_soft_limit_mb} MiB, "
        f"Hard={cfg.performance.memory_hard_limit_mb} MiB, "
        f"Max Threads={eff_threads}, Max Heavy Workers={cfg.performance.max_heavy_workers}."
    )
    return CommandResult(
        request_id=context.request.request_id,
        command_id="system.resources",
        status=CommandResultStatus.SUCCESS,
        message=msg,
        data={
            "measured": snap.to_dict(),
            "configured_budgets": {
                "memory_soft_limit_mb": cfg.performance.memory_soft_limit_mb,
                "memory_hard_limit_mb": cfg.performance.memory_hard_limit_mb,
                "min_system_available_memory_mb": cfg.performance.min_system_available_memory_mb,
                "effective_cpu_threads": eff_threads,
                "max_heavy_workers": cfg.performance.max_heavy_workers,
            },
        },
    )
