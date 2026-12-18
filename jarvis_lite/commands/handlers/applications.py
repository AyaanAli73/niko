"""Command handlers integrating ApplicationToolService with the Phase 01 command engine."""

from __future__ import annotations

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
from jarvis_lite.tools.apps import ApplicationToolService


def _get_apps_service(context: CommandContext) -> ApplicationToolService:
    svc = context.services.get("apps")
    if isinstance(svc, ApplicationToolService):
        return svc
    cfg = context.config_manager.get_config()
    svc = ApplicationToolService(
        preferred_browser=cfg.applications.preferred_browser,
        cache_enabled=cfg.applications.discovery_cache_enabled,
        cache_ttl_seconds=cfg.applications.discovery_cache_ttl_seconds,
        logger=context.logger,
    )
    context.services["apps"] = svc
    return svc


def handle_apps_open(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    tool_req = parsed_command_to_tool_request("apps.open", parsed, context)
    if tool_req is None:
        return CommandResult(
            request_id=context.request.request_id,
            command_id="apps.open",
            status=CommandResultStatus.INVALID_INPUT,
            message="Please specify which application to open (e.g., 'open chrome' or 'open notepad').",
            error_code="MISSING_APPLICATION_NAME",
        )
    return execute_tool_request_from_command(context, "apps.open", tool_req)


def handle_apps_list(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    apps_svc = _get_apps_service(context)
    flags = set(parsed.flags)
    refresh = "--refresh" in flags

    # Check optional --category <cat> passed as positional after --category
    category_filter: str | None = None
    if "--category" in flags and parsed.positional_args:
        category_filter = parsed.positional_args[0]

    if "--available" in flags:
        avail = apps_svc.list_available(force_refresh=refresh)
        items = [
            {
                "app_id": d.app_id,
                "display_name": d.display_name,
                "category": d.category.value,
                "discovery_source": disc.discovery_source,
                "launch_method": disc.launch_method.value if disc.launch_method else None,
            }
            for d, disc in avail
            if not category_filter or d.category.value.lower() == category_filter.lower()
        ]
        names = ", ".join(i["display_name"] for i in items) or "none"
        return CommandResult(
            request_id=context.request.request_id,
            command_id="apps.list",
            status=CommandResultStatus.SUCCESS,
            message=f"Installed supported applications ({len(items)}): {names}.",
            data={"filter": "available", "count": len(items), "applications": items},
        )

    supported = apps_svc.list_supported(category=category_filter)
    items = [
        {
            "app_id": d.app_id,
            "display_name": d.display_name,
            "category": d.category.value,
            "aliases": list(d.aliases),
        }
        for d in supported
    ]
    names = ", ".join(d.display_name for d in supported) or "none"
    return CommandResult(
        request_id=context.request.request_id,
        command_id="apps.list",
        status=CommandResultStatus.SUCCESS,
        message=f"Supported applications ({len(items)}): {names}.",
        data={"filter": "supported", "count": len(items), "applications": items},
    )


def handle_apps_info(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    target = " ".join(parsed.positional_args).strip()
    if not target:
        return CommandResult(
            request_id=context.request.request_id,
            command_id="apps.info",
            status=CommandResultStatus.INVALID_INPUT,
            message="Please specify an application name (e.g., 'app info chrome').",
            error_code="MISSING_APPLICATION_NAME",
        )
    apps_svc = _get_apps_service(context)
    info = apps_svc.status(target, force_refresh="--refresh" in parsed.flags)
    if not info.get("found"):
        return CommandResult(
            request_id=context.request.request_id,
            command_id="apps.info",
            status=CommandResultStatus.UNKNOWN_COMMAND,
            message=info["message"],
            data=info,
            error_code=info.get("error_code"),
        )
    running_str = "running" if info["running"] else "not running"
    msg = (
        f"{info['display_name']} ({info['app_id']}): {info['availability']} | "
        f"Source: {info['discovery_source']} | Process: {running_str} | "
        f"Visible windows: {info['visible_window_count']}"
    )
    return CommandResult(
        request_id=context.request.request_id,
        command_id="apps.info",
        status=CommandResultStatus.SUCCESS,
        message=msg,
        data=info,
        warnings=list(info.get("warnings", [])),
    )


def handle_apps_status(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    res = handle_apps_info(context, parsed)
    return CommandResult(
        request_id=res.request_id,
        command_id="apps.status",
        status=res.status,
        message=res.message,
        data=res.data,
        warnings=res.warnings,
        error_code=res.error_code,
    )
