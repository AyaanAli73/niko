"""Command handlers for Windows system controls (Phase 02, Part 2.4)."""

from __future__ import annotations

from typing import Any

from jarvis_lite.commands.models import (
    CommandContext,
    CommandResult,
    CommandResultStatus,
    ParsedCommand,
)
from jarvis_lite.commands.tool_adapter import (
    execute_tool_request_from_command,
    parsed_command_to_tool_request,
)
from jarvis_lite.tools.audio import AudioToolService
from jarvis_lite.tools.display import DisplayToolService
from jarvis_lite.tools.media import MediaToolService
from jarvis_lite.tools.power import PowerToolService
from jarvis_lite.tools.system_control.models import (
    SystemControlOperation,
    SystemControlResult,
    SystemControlStatus,
)


def _get_audio_service(context: CommandContext) -> AudioToolService:
    existing = context.services.get("audio")
    if isinstance(existing, AudioToolService):
        return existing
    cfg = context.config_manager.get_config()
    svc = AudioToolService(config=cfg, logger=context.logger)
    context.services["audio"] = svc
    return svc


def _get_display_service(context: CommandContext) -> DisplayToolService:
    existing = context.services.get("display")
    if isinstance(existing, DisplayToolService):
        return existing
    cfg = context.config_manager.get_config()
    svc = DisplayToolService(config=cfg, logger=context.logger)
    context.services["display"] = svc
    return svc


def _get_media_service(context: CommandContext) -> MediaToolService:
    existing = context.services.get("media")
    if isinstance(existing, MediaToolService):
        return existing
    cfg = context.config_manager.get_config()
    svc = MediaToolService(config=cfg, logger=context.logger)
    context.services["media"] = svc
    return svc


def _get_power_service(context: CommandContext) -> PowerToolService:
    existing = context.services.get("power")
    if isinstance(existing, PowerToolService):
        return existing
    cfg = context.config_manager.get_config()
    svc = PowerToolService(config=cfg, logger=context.logger)
    context.services["power"] = svc
    return svc


def _map_system_result(
    context: CommandContext,
    command_id: str,
    res: SystemControlResult,
) -> CommandResult:
    status_map = {
        SystemControlStatus.SUCCESS_VERIFIED: CommandResultStatus.SUCCESS,
        SystemControlStatus.ALREADY_IN_REQUESTED_STATE: CommandResultStatus.SUCCESS,
        SystemControlStatus.ADJUSTED_VALUE_VERIFIED: CommandResultStatus.SUCCESS,
        SystemControlStatus.DRY_RUN_COMPLETED: CommandResultStatus.SUCCESS,
        SystemControlStatus.ACTION_REQUESTED_UNVERIFIED: CommandResultStatus.WARNING,
        SystemControlStatus.REQUIRES_CONFIRMATION: CommandResultStatus.REQUIRES_CONFIRMATION,
        SystemControlStatus.CANCELLED: CommandResultStatus.CANCELLED,
        SystemControlStatus.FEATURE_DISABLED: CommandResultStatus.NOT_AVAILABLE,
        SystemControlStatus.DEVICE_NOT_FOUND: CommandResultStatus.NOT_AVAILABLE,
        SystemControlStatus.DEVICE_UNAVAILABLE: CommandResultStatus.NOT_AVAILABLE,
        SystemControlStatus.UNSUPPORTED_OPERATION: CommandResultStatus.NOT_AVAILABLE,
        SystemControlStatus.INVALID_ARGUMENT: CommandResultStatus.INVALID_INPUT,
        SystemControlStatus.CONFIRMATION_EXPIRED: CommandResultStatus.INVALID_INPUT,
        SystemControlStatus.TARGET_CHANGED: CommandResultStatus.FAILED,
        SystemControlStatus.PERMISSION_DENIED: CommandResultStatus.FAILED,
        SystemControlStatus.TIMEOUT: CommandResultStatus.FAILED,
        SystemControlStatus.FAILED: CommandResultStatus.FAILED,
    }
    data: dict[str, Any] = {
        "request_id": res.request_id,
        "operation": res.operation.value,
        "target_reference": res.target_reference,
        "status": res.status.value,
        "verification_level": res.verification_level.value,
        "requested_percent": res.requested_value,
        "observed_before_percent": res.observed_value_before,
        "observed_after_percent": res.observed_value_after,
        "muted": res.muted,
        "confirmation_required": res.confirmation_required,
        "side_effect_possible": res.side_effect_possible,
        "duration_ms": res.duration_ms,
    }
    if res.details:
        data["details"] = res.details

    return CommandResult(
        request_id=context.request.request_id,
        command_id=command_id,
        status=status_map.get(res.status, CommandResultStatus.FAILED),
        message=res.safe_message,
        data=data,
        warnings=list(res.warnings),
        error_code=res.error_code,
    )


def handle_audio_get_volume(context: CommandContext, _parsed: ParsedCommand) -> CommandResult:
    res = _get_audio_service(context).get_volume(
        session_id=context.session_manager.session_id,
        input_source=context.request.input_source.value,
        cancellation_token=context.cancellation_token,
    )
    return _map_system_result(context, "audio.get_volume", res)


def handle_audio_set_volume(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    tool_req = parsed_command_to_tool_request("audio.set_volume", parsed, context)
    if tool_req is None:
        return CommandResult(
            request_id=context.request.request_id,
            command_id="audio.set_volume",
            status=CommandResultStatus.INVALID_INPUT,
            message="Please specify a volume percentage between 0 and 100 (e.g., 'set volume to 40').",
            error_code="INVALID_ARGUMENT",
        )
    return execute_tool_request_from_command(context, "audio.set_volume", tool_req)


def handle_audio_increase_volume(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    dry_run = "--dry-run" in parsed.flags
    args = [a for a in parsed.positional_args if a.lower() not in {"by", "percent", "karo", "badhao"}]
    step: Any = args[0] if args else None
    res = _get_audio_service(context).increase_volume(
        step,
        dry_run=dry_run,
        session_id=context.session_manager.session_id,
        input_source=context.request.input_source.value,
        cancellation_token=context.cancellation_token,
    )
    return _map_system_result(context, "audio.increase_volume", res)


def handle_audio_decrease_volume(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    dry_run = "--dry-run" in parsed.flags
    args = [a for a in parsed.positional_args if a.lower() not in {"by", "percent", "karo", "kam"}]
    step: Any = args[0] if args else None
    res = _get_audio_service(context).decrease_volume(
        step,
        dry_run=dry_run,
        session_id=context.session_manager.session_id,
        input_source=context.request.input_source.value,
        cancellation_token=context.cancellation_token,
    )
    return _map_system_result(context, "audio.decrease_volume", res)


def handle_audio_get_mute(context: CommandContext, _parsed: ParsedCommand) -> CommandResult:
    res = _get_audio_service(context).get_mute_state(
        session_id=context.session_manager.session_id,
        input_source=context.request.input_source.value,
        cancellation_token=context.cancellation_token,
    )
    return _map_system_result(context, "audio.get_mute", res)


def handle_audio_mute(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    dry_run = "--dry-run" in parsed.flags
    res = _get_audio_service(context).mute(
        dry_run=dry_run,
        session_id=context.session_manager.session_id,
        input_source=context.request.input_source.value,
        cancellation_token=context.cancellation_token,
    )
    return _map_system_result(context, "audio.mute", res)


def handle_audio_unmute(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    dry_run = "--dry-run" in parsed.flags
    res = _get_audio_service(context).unmute(
        dry_run=dry_run,
        session_id=context.session_manager.session_id,
        input_source=context.request.input_source.value,
        cancellation_token=context.cancellation_token,
    )
    return _map_system_result(context, "audio.unmute", res)


def handle_audio_confirm(context: CommandContext, _parsed: ParsedCommand) -> CommandResult:
    svc = _get_audio_service(context)
    sess_id = context.session_manager.session_id
    pending = svc.controller.confirmations.get_active(sess_id)
    if pending is None:
        return CommandResult(
            request_id=context.request.request_id,
            command_id="audio.confirm",
            status=CommandResultStatus.INVALID_INPUT,
            message="No pending audio confirmation exists.",
            error_code="NO_PENDING_CONFIRMATION",
        )
    if pending.operation == SystemControlOperation.AUDIO_UNMUTE:
        res = svc.unmute(confirmation_reference=pending.confirmation_id, session_id=sess_id)
        return _map_system_result(context, "audio.unmute", res)
    res = svc.set_volume(
        pending.target_percent if pending.target_percent is not None else 80,
        confirmation_reference=pending.confirmation_id,
        session_id=sess_id,
    )
    return _map_system_result(context, "audio.set_volume", res)


def handle_audio_list_devices(context: CommandContext, _parsed: ParsedCommand) -> CommandResult:
    res = _get_audio_service(context).list_devices(
        session_id=context.session_manager.session_id,
        input_source=context.request.input_source.value,
        cancellation_token=context.cancellation_token,
    )
    return _map_system_result(context, "audio.list_devices", res)


def handle_display_list(context: CommandContext, _parsed: ParsedCommand) -> CommandResult:
    res = _get_display_service(context).list_displays(
        session_id=context.session_manager.session_id,
        cancellation_token=context.cancellation_token,
    )
    return _map_system_result(context, "display.list", res)


def handle_display_get_brightness(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    target = " ".join(parsed.positional_args).strip() or None
    res = _get_display_service(context).get_brightness(
        target_display=target,
        session_id=context.session_manager.session_id,
        cancellation_token=context.cancellation_token,
    )
    return _map_system_result(context, "display.get_brightness", res)


def handle_display_set_brightness(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    dry_run = "--dry-run" in parsed.flags
    args = [a for a in parsed.positional_args if a.lower() not in {"to", "percent", "karo", "kar", "do"}]
    if not args:
        return CommandResult(
            request_id=context.request.request_id,
            command_id="display.set_brightness",
            status=CommandResultStatus.INVALID_INPUT,
            message="Specify a brightness percentage (e.g., 'set brightness to 50').",
            error_code="INVALID_ARGUMENT",
        )
    if len(args) >= 2:
        target = args[0]
        percent = args[1]
    else:
        target = None
        percent = args[0]
    res = _get_display_service(context).set_brightness(
        percent,
        target_display=target,
        dry_run=dry_run,
        session_id=context.session_manager.session_id,
        cancellation_token=context.cancellation_token,
    )
    return _map_system_result(context, "display.set_brightness", res)


def handle_display_increase_brightness(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    dry_run = "--dry-run" in parsed.flags
    args = [a for a in parsed.positional_args if a.lower() not in {"by", "percent"}]
    step: Any = args[0] if args else None
    res = _get_display_service(context).increase_brightness(
        step,
        dry_run=dry_run,
        session_id=context.session_manager.session_id,
        cancellation_token=context.cancellation_token,
    )
    return _map_system_result(context, "display.increase_brightness", res)


def handle_display_decrease_brightness(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    dry_run = "--dry-run" in parsed.flags
    args = [a for a in parsed.positional_args if a.lower() not in {"by", "percent"}]
    step: Any = args[0] if args else None
    res = _get_display_service(context).decrease_brightness(
        step,
        dry_run=dry_run,
        session_id=context.session_manager.session_id,
        cancellation_token=context.cancellation_token,
    )
    return _map_system_result(context, "display.decrease_brightness", res)


def handle_battery_status(context: CommandContext, _parsed: ParsedCommand) -> CommandResult:
    res = _get_power_service(context).battery_status(session_id=context.session_manager.session_id)
    return _map_system_result(context, "battery.status", res)


def handle_power_status(context: CommandContext, _parsed: ParsedCommand) -> CommandResult:
    res = _get_power_service(context).power_status(session_id=context.session_manager.session_id)
    return _map_system_result(context, "power.status", res)


def handle_media_status(context: CommandContext, _parsed: ParsedCommand) -> CommandResult:
    res = _get_media_service(context).status(session_id=context.session_manager.session_id)
    return _map_system_result(context, "media.status", res)


def handle_media_play(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    target = " ".join(parsed.positional_args).strip() or None
    res = _get_media_service(context).play(
        target=target,
        dry_run="--dry-run" in parsed.flags,
        session_id=context.session_manager.session_id,
    )
    return _map_system_result(context, "media.play", res)


def handle_media_pause(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    target = " ".join(parsed.positional_args).strip() or None
    res = _get_media_service(context).pause(
        target=target,
        dry_run="--dry-run" in parsed.flags,
        session_id=context.session_manager.session_id,
    )
    return _map_system_result(context, "media.pause", res)


def handle_media_next(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    target = " ".join(parsed.positional_args).strip() or None
    res = _get_media_service(context).next(
        target=target,
        dry_run="--dry-run" in parsed.flags,
        session_id=context.session_manager.session_id,
    )
    return _map_system_result(context, "media.next", res)


def handle_media_previous(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    target = " ".join(parsed.positional_args).strip() or None
    res = _get_media_service(context).previous(
        target=target,
        dry_run="--dry-run" in parsed.flags,
        session_id=context.session_manager.session_id,
    )
    return _map_system_result(context, "media.previous", res)


def _handle_power_action(context: CommandContext, parsed: ParsedCommand, cmd_id: str, action: str) -> CommandResult:
    dry_run = "--dry-run" in parsed.flags
    force = "--force" in parsed.flags
    svc = _get_power_service(context)
    sess_id = context.session_manager.session_id
    src = context.request.input_source.value
    fn_map = {
        "lock": lambda: svc.lock(dry_run=dry_run, session_id=sess_id, input_source=src),
        "sleep": lambda: svc.sleep(dry_run=dry_run, session_id=sess_id, input_source=src),
        "hibernate": lambda: svc.hibernate(dry_run=dry_run, session_id=sess_id, input_source=src),
        "shutdown": lambda: svc.shutdown(dry_run=dry_run, force=force, session_id=sess_id, input_source=src),
        "restart": lambda: svc.restart(dry_run=dry_run, force=force, session_id=sess_id, input_source=src),
    }
    res = fn_map[action]()
    return _map_system_result(context, cmd_id, res)


def handle_power_lock(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    return _handle_power_action(context, parsed, "power.lock", "lock")


def handle_power_sleep(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    return _handle_power_action(context, parsed, "power.sleep", "sleep")


def handle_power_hibernate(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    return _handle_power_action(context, parsed, "power.hibernate", "hibernate")


def handle_power_shutdown(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    return _handle_power_action(context, parsed, "power.shutdown", "shutdown")


def handle_power_restart(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    return _handle_power_action(context, parsed, "power.restart", "restart")


def handle_power_confirm(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    svc = _get_power_service(context)
    sess_id = context.session_manager.session_id
    pending = svc.power_controller.confirmations.get_active(session_id=sess_id)
    if pending is None:
        return CommandResult(
            request_id=context.request.request_id,
            command_id="power.confirm",
            status=CommandResultStatus.INVALID_INPUT,
            message="No pending power confirmation exists.",
            error_code="NO_PENDING_CONFIRMATION",
        )
    phrase = parsed.matched_phrase.lower()
    expected_name = pending.operation.value.replace("POWER_", "").lower()
    if expected_name not in phrase:
        return CommandResult(
            request_id=context.request.request_id,
            command_id="power.confirm",
            status=CommandResultStatus.INVALID_INPUT,
            message=f"Pending confirmation is for '{expected_name}', not '{phrase}'.",
            error_code="CONFIRMATION_MISMATCH",
        )
    res = svc._run_power(
        pending.operation,
        confirmation_reference=pending.confirmation_id,
        session_id=sess_id,
        input_source=context.request.input_source.value,
        cancellation_token=context.cancellation_token,
    )
    return _map_system_result(context, f"power.{expected_name}", res)


def handle_ambiguous_close_or_mute(context: CommandContext, _parsed: ParsedCommand) -> CommandResult:
    return CommandResult(
        request_id=context.request.request_id,
        command_id="system.clarify",
        status=CommandResultStatus.INVALID_INPUT,
        message=(
            "Kya band karna hai, sir? Please specify cleanly: e.g., 'sound band karo' (mute audio), "
            "'notepad band karo' (close app), ya 'jarvis band ho jao' (exit assistant)."
        ),
        error_code="AMBIGUOUS_COMMAND",
    )
