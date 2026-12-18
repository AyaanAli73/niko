"""Read-only configuration inspection handlers."""

from __future__ import annotations

import json

from jarvis_lite.commands.models import (
    CommandContext,
    CommandResult,
    CommandResultStatus,
    ParsedCommand,
)


def handle_config(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    snapshot = context.config_manager.get_snapshot()
    flags = set(parsed.flags)

    if "--validate" in flags:
        try:
            reloaded = context.config_manager.reload()
            return CommandResult(
                request_id=context.request.request_id,
                command_id="config.show",
                status=CommandResultStatus.WARNING if reloaded.warnings else CommandResultStatus.SUCCESS,
                message=f"Configuration is VALID (schema v{reloaded.config.schema_version}, profile={reloaded.effective_profile}).",
                data={"valid": True, "warnings": reloaded.warnings},
                warnings=list(reloaded.warnings),
            )
        except Exception as exc:  # noqa: BLE001
            return CommandResult(
                request_id=context.request.request_id,
                command_id="config.show",
                status=CommandResultStatus.FAILED,
                message=f"Configuration validation failed: {exc}",
                error_code="CONFIG_INVALID",
            )

    if "--sources" in flags:
        return CommandResult(
            request_id=context.request.request_id,
            command_id="config.show",
            status=CommandResultStatus.SUCCESS,
            message="Configuration sources (precedence order): " + ", ".join(snapshot.sources),
            data={"sources": snapshot.sources, "explicit_overrides": snapshot.explicit_overrides},
        )

    if "--effective" in flags:
        eff_dict = snapshot.config.to_dict()
        return CommandResult(
            request_id=context.request.request_id,
            command_id="config.show",
            status=CommandResultStatus.SUCCESS,
            message="Effective configuration:\n" + json.dumps(eff_dict, indent=2),
            data={"effective_config": eff_dict},
        )

    msg = (
        f"Configuration: schema v{snapshot.config.schema_version} | "
        f"Language={snapshot.config.application.language} | "
        f"Effective Profile={snapshot.effective_profile} | "
        f"Sources={', '.join(snapshot.sources)}"
    )
    return CommandResult(
        request_id=context.request.request_id,
        command_id="config.show",
        status=CommandResultStatus.SUCCESS,
        message=msg,
        data=snapshot.to_dict(),
        warnings=list(snapshot.warnings),
    )


def handle_profile(context: CommandContext, _parsed: ParsedCommand) -> CommandResult:
    snap = context.config_manager.get_snapshot()
    msg = (
        f"Performance Profile — Requested: {snap.requested_profile} | "
        f"Recommended Hardware: {snap.recommended_hardware_profile} | "
        f"Effective: {snap.effective_profile}"
    )
    if snap.constraints_applied:
        msg += " | Constraints: " + "; ".join(snap.constraints_applied)
    return CommandResult(
        request_id=context.request.request_id,
        command_id="config.profile",
        status=CommandResultStatus.WARNING if snap.warnings else CommandResultStatus.SUCCESS,
        message=msg,
        data={
            "requested_profile": snap.requested_profile,
            "recommended_hardware_profile": snap.recommended_hardware_profile,
            "effective_profile": snap.effective_profile,
            "constraints_applied": snap.constraints_applied,
        },
        warnings=list(snap.warnings),
    )
