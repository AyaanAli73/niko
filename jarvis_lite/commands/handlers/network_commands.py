"""Command handlers for local network status and authorized destination diagnostics."""

from __future__ import annotations

from typing import Any

from jarvis_lite.commands.models import (
    CommandContext,
    CommandResult,
    ParsedCommand,
)
from jarvis_lite.commands.tool_adapter import execute_tool_request_from_command
from jarvis_lite.tools.contracts import ToolRequest


def handle_network_status(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    dry_run = "--dry-run" in set(parsed.flags)
    req = ToolRequest(
        request_id=context.request.request_id,
        tool_id="network.status",
        arguments={},
        dry_run=dry_run,
    )
    return execute_tool_request_from_command(context, "network.status", req)


def handle_network_diagnose(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    flags = set(parsed.flags)
    dry_run = "--dry-run" in flags
    prov = "google"
    for tok in parsed.positional_args:
        low = tok.strip().lower()
        if low in {"google", "youtube"}:
            prov = low
            break
    # Explicit user prompt or --authorize-probe triggers authorized check; otherwise respects config gate
    authorized = "--authorize-probe" in flags or parsed.matched_phrase == "diagnose connection"
    arguments: dict[str, Any] = {"provider": prov, "authorized": authorized}
    req = ToolRequest(
        request_id=context.request.request_id,
        tool_id="network.diagnose",
        arguments=arguments,
        dry_run=dry_run,
    )
    return execute_tool_request_from_command(context, "network.diagnose", req)
