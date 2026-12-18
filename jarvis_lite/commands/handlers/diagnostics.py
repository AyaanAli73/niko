"""Read-only diagnostic command handlers."""

from __future__ import annotations

from jarvis_lite.commands.models import (
    CommandContext,
    CommandResult,
    CommandResultStatus,
    ParsedCommand,
)
from jarvis_lite.core.health import run_health_check
from scripts.verify_environment import run_environment_verification


def handle_doctor(context: CommandContext, _parsed: ParsedCommand) -> CommandResult:
    health = run_health_check(config_manager=context.config_manager)
    status = (
        CommandResultStatus.SUCCESS
        if health.overall_status == "HEALTHY"
        else (
            CommandResultStatus.WARNING
            if health.foundation_ready
            else CommandResultStatus.FAILED
        )
    )
    msg = (
        f"Doctor Check: {health.overall_status} (Foundation Ready: {health.foundation_ready}) | "
        f"Profile: {health.effective_profile} | Config: {health.configuration_status}"
    )
    if health.errors:
        msg += " | Errors: " + "; ".join(health.errors)
    elif health.warnings:
        msg += " | Warnings: " + "; ".join(health.warnings)

    return CommandResult(
        request_id=context.request.request_id,
        command_id="diagnostics.doctor",
        status=status,
        message=msg,
        data=health.to_dict(),
        warnings=list(health.warnings),
    )


def handle_environment(context: CommandContext, _parsed: ParsedCommand) -> CommandResult:
    env_report = run_environment_verification()
    failed = [c for c in env_report.checks if c.status == "FAILED" and c.required]
    status = CommandResultStatus.FAILED if failed else CommandResultStatus.SUCCESS
    msg = (
        f"Environment: Python {env_report.python['version']} ({env_report.python['bits']}-bit) | "
        f"In .venv: {env_report.virtual_environment['in_venv']} | "
        f"Readiness: {env_report.readiness}"
    )
    return CommandResult(
        request_id=context.request.request_id,
        command_id="diagnostics.environment",
        status=status,
        message=msg,
        data=env_report.to_dict(),
        warnings=list(env_report.warnings),
    )


def handle_diagnostics(context: CommandContext, _parsed: ParsedCommand) -> CommandResult:
    msg = (
        "Diagnostic commands available inside shell: 'doctor', 'environment', 'status', 'ram', 'cpu', 'storage', 'resources'.\n"
        "To run the full 5-second hardware baseline audit and save reports, run:\n"
        "  python -m scripts.hardware_audit"
    )
    return CommandResult(
        request_id=context.request.request_id,
        command_id="diagnostics.summary",
        status=CommandResultStatus.SUCCESS,
        message=msg,
        data={"full_audit_cli": "python -m scripts.hardware_audit"},
    )
