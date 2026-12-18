"""Command handlers for Windows window management (Phase 02, Part 2.2)."""

from __future__ import annotations

from jarvis_lite.commands.models import (
    CommandContext,
    CommandResult,
    CommandResultStatus,
    ParsedCommand,
)
from jarvis_lite.tools.apps import ApplicationToolService
from jarvis_lite.tools.window_management.errors import WindowConfirmationError
from jarvis_lite.tools.window_management.models import (
    PlacementPreset,
    WindowActionResult,
    WindowActionStatus,
)
from jarvis_lite.tools.windows import WindowToolService


def _get_windows_service(context: CommandContext) -> WindowToolService:
    svc = context.services.get("windows")
    if isinstance(svc, WindowToolService):
        return svc
    apps_svc = context.services.get("apps")
    app_reg = apps_svc.registry if isinstance(apps_svc, ApplicationToolService) else None
    cfg = context.config_manager.get_config()
    svc = WindowToolService(
        app_registry=app_reg,
        preferred_browser=cfg.applications.preferred_browser,
        selection_ttl_seconds=float(cfg.window_management.selection_timeout_seconds),
        confirmation_ttl_seconds=float(cfg.window_management.confirmation_timeout_seconds),
        logger=context.logger,
    )
    context.services["windows"] = svc
    return svc


def _map_window_result(
    context: CommandContext,
    command_id: str,
    res: WindowActionResult,
) -> CommandResult:
    status_map = {
        WindowActionStatus.SUCCESS_VERIFIED: CommandResultStatus.SUCCESS,
        WindowActionStatus.ALREADY_IN_REQUESTED_STATE: CommandResultStatus.SUCCESS,
        WindowActionStatus.DRY_RUN_COMPLETED: CommandResultStatus.SUCCESS,
        WindowActionStatus.ACTION_REQUESTED_UNVERIFIED: CommandResultStatus.WARNING,
        WindowActionStatus.WAITING_FOR_USER: CommandResultStatus.WARNING,
        WindowActionStatus.REQUIRES_CONFIRMATION: CommandResultStatus.REQUIRES_CONFIRMATION,
        WindowActionStatus.CANCELLED: CommandResultStatus.CANCELLED,
        WindowActionStatus.TARGET_NOT_FOUND: CommandResultStatus.NOT_AVAILABLE,
        WindowActionStatus.TARGET_AMBIGUOUS: CommandResultStatus.INVALID_INPUT,
        WindowActionStatus.TARGET_STALE: CommandResultStatus.FAILED,
        WindowActionStatus.TARGET_RESTRICTED: CommandResultStatus.FAILED,
        WindowActionStatus.INVALID_ARGUMENT: CommandResultStatus.INVALID_INPUT,
        WindowActionStatus.UNSUPPORTED_OPERATION: CommandResultStatus.NOT_AVAILABLE,
        WindowActionStatus.PERMISSION_DENIED: CommandResultStatus.FAILED,
        WindowActionStatus.TIMEOUT: CommandResultStatus.FAILED,
        WindowActionStatus.FAILED: CommandResultStatus.FAILED,
    }
    data = res.to_dict()
    data["operation_status"] = res.status.value
    return CommandResult(
        request_id=context.request.request_id,
        command_id=command_id,
        status=status_map.get(res.status, CommandResultStatus.FAILED),
        message=res.message,
        data=data,
        warnings=list(res.warnings),
        error_code=res.error_code,
    )


def _strip_window_keyword(args: tuple[str, ...]) -> str:
    tokens = list(args)
    if tokens and tokens[0].lower() == "window":
        tokens = tokens[1:]
    return " ".join(tokens).strip()


def handle_windows_list(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    svc = _get_windows_service(context)
    flags = set(parsed.flags)
    app_filter = " ".join(parsed.positional_args).strip() or None
    only_min = "--minimized" in flags
    only_max = "--maximized" in flags
    wins = svc.list(app=app_filter, only_minimized=only_min, only_maximized=only_max)

    manageable = [w for w in wins if w.manageable]
    if not manageable:
        return CommandResult(
            request_id=context.request.request_id,
            command_id="windows.list",
            status=CommandResultStatus.SUCCESS,
            message="No manageable open application windows found.",
            data={"count": 0, "windows": []},
        )

    lines = [f"Open Windows ({len(manageable)}):"]
    for w in manageable:
        fg_tag = " [ACTIVE]" if w.foreground else ""
        lines.append(
            f"  {w.window_id:<4} | {w.app_display_name:<20} | {w.state.value:<9} | {w.monitor_id or '?'}{fg_tag}"
        )
    return CommandResult(
        request_id=context.request.request_id,
        command_id="windows.list",
        status=CommandResultStatus.SUCCESS,
        message="\n".join(lines),
        data={"count": len(manageable), "windows": [w.to_dict(include_title=False) for w in manageable]},
    )


def handle_windows_active(context: CommandContext, _parsed: ParsedCommand) -> CommandResult:
    svc = _get_windows_service(context)
    win = svc.active()
    if win is None:
        return CommandResult(
            request_id=context.request.request_id,
            command_id="windows.active",
            status=CommandResultStatus.WARNING,
            message="Could not detect the current foreground window.",
        )
    msg = (
        f"Active Window: {win.app_display_name} "
        f"({win.app_id or 'unsupported/unknown'}) | State: {win.state.value} | "
        f"Manageable: {win.manageable} | Monitor: {win.monitor_id or 'unknown'}"
    )
    return CommandResult(
        request_id=context.request.request_id,
        command_id="windows.active",
        status=CommandResultStatus.SUCCESS,
        message=msg,
        data=win.to_dict(include_title=False),
    )


def handle_windows_focus(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    target = _strip_window_keyword(parsed.positional_args)
    if not target:
        return CommandResult(
            request_id=context.request.request_id,
            command_id="windows.focus",
            status=CommandResultStatus.INVALID_INPUT,
            message="Specify which window or app to focus (e.g., 'focus chrome').",
            error_code="MISSING_TARGET",
        )
    svc = _get_windows_service(context)
    res = svc.focus(
        target,
        dry_run="--dry-run" in parsed.flags,
        cancellation_token=context.cancellation_token,
        config_manager=context.config_manager,
        session_id=context.request.session_id,
        input_source=context.request.input_source.value,
    )
    return _map_window_result(context, "windows.focus", res)


def handle_windows_minimize(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    target = _strip_window_keyword(parsed.positional_args)
    if not target:
        return CommandResult(
            request_id=context.request.request_id,
            command_id="windows.minimize",
            status=CommandResultStatus.INVALID_INPUT,
            message="Specify which window or app to minimize (e.g., 'minimize chrome').",
            error_code="MISSING_TARGET",
        )
    svc = _get_windows_service(context)
    res = svc.minimize(
        target,
        dry_run="--dry-run" in parsed.flags,
        cancellation_token=context.cancellation_token,
        config_manager=context.config_manager,
        session_id=context.request.session_id,
        input_source=context.request.input_source.value,
    )
    return _map_window_result(context, "windows.minimize", res)


def handle_windows_maximize(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    target = _strip_window_keyword(parsed.positional_args)
    if not target:
        return CommandResult(
            request_id=context.request.request_id,
            command_id="windows.maximize",
            status=CommandResultStatus.INVALID_INPUT,
            message="Specify which window or app to maximize (e.g., 'maximize notepad').",
            error_code="MISSING_TARGET",
        )
    svc = _get_windows_service(context)
    res = svc.maximize(
        target,
        dry_run="--dry-run" in parsed.flags,
        cancellation_token=context.cancellation_token,
        config_manager=context.config_manager,
        session_id=context.request.session_id,
        input_source=context.request.input_source.value,
    )
    return _map_window_result(context, "windows.maximize", res)


def handle_windows_restore(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    target = _strip_window_keyword(parsed.positional_args)
    if not target:
        return CommandResult(
            request_id=context.request.request_id,
            command_id="windows.restore",
            status=CommandResultStatus.INVALID_INPUT,
            message="Specify which window or app to restore (e.g., 'restore chrome').",
            error_code="MISSING_TARGET",
        )
    svc = _get_windows_service(context)
    res = svc.restore(
        target,
        dry_run="--dry-run" in parsed.flags,
        cancellation_token=context.cancellation_token,
        config_manager=context.config_manager,
        session_id=context.request.session_id,
        input_source=context.request.input_source.value,
    )
    return _map_window_result(context, "windows.restore", res)


def handle_windows_move(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    # Expected positional: <target> <x> <y>  (or <target> to <x> <y>)
    tokens = [t for t in parsed.positional_args if t.lower() != "to"]
    if len(tokens) < 3:
        return CommandResult(
            request_id=context.request.request_id,
            command_id="windows.move",
            status=CommandResultStatus.INVALID_INPUT,
            message="Usage: move <app|W1> to <x> <y>",
            error_code="INVALID_ARGUMENTS",
        )
    try:
        x = int(tokens[-2])
        y = int(tokens[-1])
    except ValueError:
        return CommandResult(
            request_id=context.request.request_id,
            command_id="windows.move",
            status=CommandResultStatus.INVALID_INPUT,
            message="Move coordinates must be integers (e.g., 'move notepad to 100 100').",
            error_code="INVALID_ARGUMENTS",
        )
    target = " ".join(tokens[:-2]).strip()
    svc = _get_windows_service(context)
    res = svc.move(
        target,
        x,
        y,
        dry_run="--dry-run" in parsed.flags,
        cancellation_token=context.cancellation_token,
        config_manager=context.config_manager,
        session_id=context.request.session_id,
        input_source=context.request.input_source.value,
    )
    return _map_window_result(context, "windows.move", res)


def handle_windows_resize(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    tokens = [t for t in parsed.positional_args if t.lower() not in {"to", "by"}]
    if len(tokens) < 3:
        return CommandResult(
            request_id=context.request.request_id,
            command_id="windows.resize",
            status=CommandResultStatus.INVALID_INPUT,
            message="Usage: resize <app|W1> <width> <height>",
            error_code="INVALID_ARGUMENTS",
        )
    try:
        w = int(tokens[-2])
        h = int(tokens[-1])
    except ValueError:
        return CommandResult(
            request_id=context.request.request_id,
            command_id="windows.resize",
            status=CommandResultStatus.INVALID_INPUT,
            message="Width and height must be integers (e.g., 'resize notepad 800 600').",
            error_code="INVALID_ARGUMENTS",
        )
    target = " ".join(tokens[:-2]).strip()
    svc = _get_windows_service(context)
    res = svc.resize(
        target,
        w,
        h,
        dry_run="--dry-run" in parsed.flags,
        cancellation_token=context.cancellation_token,
        config_manager=context.config_manager,
        session_id=context.request.session_id,
        input_source=context.request.input_source.value,
    )
    return _map_window_result(context, "windows.resize", res)


def handle_windows_place(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    # Expected positional: <target> <left|right|center|top_left|...>
    if len(parsed.positional_args) < 2:
        return CommandResult(
            request_id=context.request.request_id,
            command_id="windows.place",
            status=CommandResultStatus.INVALID_INPUT,
            message="Usage: snap <app|W1> <left|right|center>",
            error_code="INVALID_ARGUMENTS",
        )
    preset_raw = parsed.positional_args[-1].lower()
    preset_map = {
        "left": PlacementPreset.LEFT_HALF,
        "left_half": PlacementPreset.LEFT_HALF,
        "right": PlacementPreset.RIGHT_HALF,
        "right_half": PlacementPreset.RIGHT_HALF,
        "center": PlacementPreset.CENTER,
        "top_left": PlacementPreset.TOP_LEFT,
        "top_right": PlacementPreset.TOP_RIGHT,
        "bottom_left": PlacementPreset.BOTTOM_LEFT,
        "bottom_right": PlacementPreset.BOTTOM_RIGHT,
    }
    preset = preset_map.get(preset_raw)
    if preset is None:
        return CommandResult(
            request_id=context.request.request_id,
            command_id="windows.place",
            status=CommandResultStatus.INVALID_INPUT,
            message=f"Unsupported placement preset '{preset_raw}'. Use left, right, or center.",
            error_code="INVALID_PRESET",
        )
    target = " ".join(parsed.positional_args[:-1]).strip()
    svc = _get_windows_service(context)
    res = svc.place(
        target,
        preset,
        dry_run="--dry-run" in parsed.flags,
        cancellation_token=context.cancellation_token,
        config_manager=context.config_manager,
        session_id=context.request.session_id,
        input_source=context.request.input_source.value,
    )
    return _map_window_result(context, "windows.place", res)


def handle_windows_move_to_monitor(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    if len(parsed.positional_args) < 2:
        return CommandResult(
            request_id=context.request.request_id,
            command_id="windows.move_to_monitor",
            status=CommandResultStatus.INVALID_INPUT,
            message="Usage: move <app|W1> to monitor <1|2|primary>",
            error_code="INVALID_ARGUMENTS",
        )
    monitor_sel = parsed.positional_args[-1]
    target = " ".join(parsed.positional_args[:-1]).strip()
    svc = _get_windows_service(context)
    res = svc.move_to_monitor(
        target,
        monitor_sel,
        dry_run="--dry-run" in parsed.flags,
        cancellation_token=context.cancellation_token,
        config_manager=context.config_manager,
        session_id=context.request.session_id,
        input_source=context.request.input_source.value,
    )
    return _map_window_result(context, "windows.move_to_monitor", res)


def handle_windows_close(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    target = _strip_window_keyword(parsed.positional_args)
    if not target:
        return CommandResult(
            request_id=context.request.request_id,
            command_id="windows.close",
            status=CommandResultStatus.INVALID_INPUT,
            message="Specify which window or app to close (e.g., 'close notepad').",
            error_code="MISSING_TARGET",
        )
    svc = _get_windows_service(context)
    res = svc.close(
        target,
        dry_run="--dry-run" in parsed.flags,
        cancellation_token=context.cancellation_token,
        config_manager=context.config_manager,
        session_id=context.request.session_id,
        input_source=context.request.input_source.value,
    )
    return _map_window_result(context, "windows.close", res)


def handle_windows_confirm(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    svc = _get_windows_service(context)
    phrase = parsed.matched_phrase.lower()
    if phrase in {"no", "cancel", "nahi", "mat karo"}:
        try:
            svc.confirmations.reject_pending()
            return CommandResult(
                request_id=context.request.request_id,
                command_id="windows.confirm",
                status=CommandResultStatus.CANCELLED,
                message="Pending window close operation cancelled.",
            )
        except WindowConfirmationError as exc:
            return CommandResult(
                request_id=context.request.request_id,
                command_id="windows.confirm",
                status=CommandResultStatus.INVALID_INPUT,
                message=str(exc),
                error_code=exc.error_code,
            )

    res = svc.confirm_pending_close(
        session_id=context.request.session_id,
        config_manager=context.config_manager,
    )
    if res is None:
        return CommandResult(
            request_id=context.request.request_id,
            command_id="windows.confirm",
            status=CommandResultStatus.INVALID_INPUT,
            message="No pending window operation requires confirmation.",
            error_code="NO_PENDING_CONFIRMATION",
        )
    return _map_window_result(context, "windows.close", res)


def handle_monitors_list(context: CommandContext, _parsed: ParsedCommand) -> CommandResult:
    svc = _get_windows_service(context)
    mons = svc.list_monitors()
    if not mons:
        return CommandResult(
            request_id=context.request.request_id,
            command_id="monitors.list",
            status=CommandResultStatus.WARNING,
            message="No monitors detected.",
            data={"count": 0, "monitors": []},
        )
    lines = [f"Connected Monitors ({len(mons)}):"]
    for m in mons:
        prim = " [PRIMARY]" if m.is_primary else ""
        dpi = f", DPI={m.dpi_x}" if m.dpi_x else ""
        lines.append(
            f"  {m.monitor_id} | {m.bounds.width}x{m.bounds.height} | "
            f"WorkArea=({m.work_area.left},{m.work_area.top},{m.work_area.width}x{m.work_area.height}){dpi}{prim}"
        )
    return CommandResult(
        request_id=context.request.request_id,
        command_id="monitors.list",
        status=CommandResultStatus.SUCCESS,
        message="\n".join(lines),
        data={"count": len(mons), "monitors": [m.to_dict() for m in mons]},
    )
