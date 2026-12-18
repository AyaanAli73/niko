"""General command handlers: help, greet, about, version, capabilities."""

from __future__ import annotations

from jarvis_lite.commands.models import (
    CommandAvailability,
    CommandContext,
    CommandResult,
    CommandResultStatus,
    ParsedCommand,
)
from jarvis_lite.project_info import APP_NAME, TARGET_PLATFORM, VERSION


def handle_help(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    registry = context.registry
    if parsed.positional_args:
        target = parsed.positional_args[0]
        defn = registry.get_help(target)
        if defn is None:
            return CommandResult(
                request_id=context.request.request_id,
                command_id="general.help",
                status=CommandResultStatus.UNKNOWN_COMMAND,
                message=f"No command found matching '{target}'. Type 'help' to list all commands.",
                error_code="HELP_TARGET_NOT_FOUND",
            )
        return CommandResult(
            request_id=context.request.request_id,
            command_id="general.help",
            status=CommandResultStatus.SUCCESS,
            message=(
                f"{defn.display_name} ({defn.command_id}) — {defn.description}\n"
                f"Availability: {defn.availability.value} ({defn.introduced_in_phase})\n"
                f"Aliases     : {', '.join(defn.aliases)}\n"
                f"Flags       : {', '.join(defn.allowed_flags) if defn.allowed_flags else 'none'}\n"
                f"Examples    : {', '.join(defn.examples) if defn.examples else defn.aliases[0]}"
            ),
            data={
                "command_id": defn.command_id,
                "display_name": defn.display_name,
                "description": defn.description,
                "availability": defn.availability.value,
                "aliases": list(defn.aliases),
                "allowed_flags": list(defn.allowed_flags),
                "examples": list(defn.examples),
            },
        )

    available = registry.get_available_commands()
    grouped: dict[str, list[dict[str, str]]] = {}
    lines = ["Currently available commands:"]
    current_cat = None
    for cmd in available:
        cat = cmd.category.value
        if cat != current_cat:
            current_cat = cat
            lines.append(f"\n[{cat}]")
        lines.append(f"  {cmd.aliases[0]:<16} - {cmd.description}")
        grouped.setdefault(cat, []).append(
            {"command_id": cmd.command_id, "primary_alias": cmd.aliases[0], "description": cmd.description}
        )
    lines.append('\nType "help <command>" for aliases and examples.')
    return CommandResult(
        request_id=context.request.request_id,
        command_id="general.help",
        status=CommandResultStatus.SUCCESS,
        message="\n".join(lines),
        data={"commands_by_category": grouped},
    )


def handle_greet(context: CommandContext, _parsed: ParsedCommand) -> CommandResult:
    cfg = context.config_manager.get_config()
    addr = cfg.voice.address_user_as or "sir"
    lang = cfg.application.language

    if lang == "hindi":
        msg = f"नमस्ते {addr}! मैं JARVIS Lite हूँ (Rule-based मोड)। बताइए, आपकी क्या मदद करूँ?"
    elif lang == "hinglish":
        msg = f"Hello {addr}! Main online hoon (rule-based mode). Batayein, kya madad karun?"
    else:
        msg = f"Hello {addr}! I'm online in rule-based mode. How can I assist you?"

    return CommandResult(
        request_id=context.request.request_id,
        command_id="general.greet",
        status=CommandResultStatus.SUCCESS,
        message=msg,
        data={"language": lang, "ai_mode": "rule-based"},
    )


def handle_about(context: CommandContext, _parsed: ParsedCommand) -> CommandResult:
    msg = (
        f"{APP_NAME} v{VERSION} ({TARGET_PLATFORM})\n"
        "Architecture: Modular, offline-first, CPU-first personal desktop assistant.\n"
        "Current Phase: Phase 01, Part 1.4 (Typed Command Shell).\n"
        "Implemented: Hardware audit, environment verification, central config, logging, health checks, and typed command shell."
    )
    return CommandResult(
        request_id=context.request.request_id,
        command_id="general.about",
        status=CommandResultStatus.SUCCESS,
        message=msg,
        data={
            "name": APP_NAME,
            "version": VERSION,
            "platform": TARGET_PLATFORM,
            "phase": "01",
            "part": "1.4",
            "offline_first": True,
        },
    )


def handle_version(context: CommandContext, _parsed: ParsedCommand) -> CommandResult:
    return CommandResult(
        request_id=context.request.request_id,
        command_id="general.version",
        status=CommandResultStatus.SUCCESS,
        message=f"{APP_NAME} version {VERSION}",
        data={"name": APP_NAME, "version": VERSION},
    )


def handle_capabilities(context: CommandContext, _parsed: ParsedCommand) -> CommandResult:
    all_cmds = context.registry.list_commands()
    available = [c for c in all_cmds if c.availability == CommandAvailability.AVAILABLE]
    disabled = [c for c in all_cmds if c.availability == CommandAvailability.DISABLED]
    planned = [c for c in all_cmds if c.availability == CommandAvailability.NOT_IMPLEMENTED]

    lines = [
        f"Available ({len(available)}): " + ", ".join(c.aliases[0] for c in available),
        f"Disabled ({len(disabled)}): " + (", ".join(c.aliases[0] for c in disabled) if disabled else "none"),
        f"Planned / Not Implemented ({len(planned)}): "
        + ", ".join(f"{c.display_name} ({c.introduced_in_phase})" for c in planned),
    ]
    return CommandResult(
        request_id=context.request.request_id,
        command_id="general.capabilities",
        status=CommandResultStatus.SUCCESS,
        message="\n".join(lines),
        data={
            "available": [c.command_id for c in available],
            "disabled": [c.command_id for c in disabled],
            "planned": [
                {"command_id": c.command_id, "phase": c.introduced_in_phase} for c in planned
            ],
        },
    )
