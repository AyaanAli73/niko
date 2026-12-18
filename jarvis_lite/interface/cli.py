"""Primary CLI entry point for JARVIS Lite (interactive shell and one-shot execution)."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import TextIO

from jarvis_lite.commands.models import CommandResultStatus, InputSource
from jarvis_lite.config.errors import ConfigurationError
from jarvis_lite.core.application import JarvisApplication
from jarvis_lite.interface.formatter import format_result_json, format_result_text
from jarvis_lite.interface.shell import InteractiveShell
from jarvis_lite.project_info import APP_NAME, VERSION


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m jarvis_lite",
        description="JARVIS Lite — Offline-first typed personal desktop assistant (Phase 01, Part 1.4).",
    )
    parser.add_argument(
        "--version",
        action="store_true",
        help="Show application version and exit.",
    )
    parser.add_argument(
        "--command",
        type=str,
        default=None,
        help="Execute a single command non-interactively and exit.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Output machine-readable JSON (requires --command).",
    )
    parser.add_argument(
        "--route-only",
        action="store_true",
        help="Inspect deterministic BrainRouter decision without executing any tool (requires --command).",
    )
    parser.add_argument(
        "--model-preview",
        action="store_true",
        help="Run fast-path routing first, and preview local AI response without tool execution if unresolved (requires --command).",
    )
    parser.add_argument(
        "--plan-only",
        action="store_true",
        help="Run fast-path routing first, and generate + validate a structured AIProposal without executing any tool (requires --command).",
    )
    parser.add_argument(
        "--list-commands",
        action="store_true",
        help="List all registered commands and exit.",
    )
    parser.add_argument(
        "--no-color",
        action="store_true",
        help="Disable ANSI color escape codes.",
    )
    parser.add_argument(
        "--no-banner",
        action="store_true",
        help="Suppress the interactive startup banner.",
    )
    return parser


def main(
    argv: list[str] | None = None,
    *,
    project_root: Path | None = None,
    input_stream: TextIO | None = None,
    output_stream: TextIO | None = None,
) -> int:
    """Run JARVIS Lite CLI and return documented exit code (0, 1, 2, or 130)."""
    out = output_stream if output_stream is not None else sys.stdout
    parser = _build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return int(exc.code) if isinstance(exc.code, int) and exc.code == 0 else 2

    if args.version:
        out.write(f"{APP_NAME} {VERSION}\n")
        return 0

    if args.json and args.command is None:
        print("Error: --json requires --command.", file=sys.stderr)
        return 2

    if args.route_only and args.command is None:
        print("Error: --route-only requires --command.", file=sys.stderr)
        return 2

    if args.model_preview and args.command is None:
        print("Error: --model-preview requires --command.", file=sys.stderr)
        return 2

    if args.plan_only and args.command is None:
        print("Error: --plan-only requires --command.", file=sys.stderr)
        return 2

    mode_flags = sum(1 for flag in (args.route_only, args.model_preview, args.plan_only) if flag)
    if mode_flags > 1:
        print("Error: --route-only, --model-preview, and --plan-only cannot be combined.", file=sys.stderr)
        return 2

    if args.command is not None and args.list_commands:
        print("Error: --command and --list-commands cannot be combined.", file=sys.stderr)
        return 2

    app = JarvisApplication(project_root=project_root)
    try:
        app.initialize()
    except ConfigurationError as exc:
        print(f"Configuration initialization failed: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:  # noqa: BLE001
        print(f"Application initialization error: {exc}", file=sys.stderr)
        return 2

    try:
        if args.list_commands:
            for cmd in app.registry.list_commands():
                out.write(
                    f"{cmd.command_id:<24} [{cmd.availability.value:<15}] "
                    f"aliases: {', '.join(cmd.aliases[:3])}\n"
                )
            return 0

        if args.command is not None and args.route_only:
            decision = app.command_service.route_only(
                args.command,
                input_source=InputSource.CLI_ONESHOT,
            )
            if args.json:
                out.write(app.command_service.brain_router.decision_to_json(decision) + "\n")
            else:
                prop = decision.tool_proposal
                target_str = (
                    f"{prop.tool_id} args={prop.arguments}"
                    if prop is not None
                    else (decision.existing_command_id or "none")
                )
                out.write(
                    f"ROUTE > status={decision.status.value} route_type={decision.route_type.value} "
                    f"intent={decision.intent_id} rule={decision.matched_rule_id} "
                    f"target={target_str} executed={decision.executed}\n"
                    f"Message: {decision.message}\n"
                )
            return 0 if decision.status.value != "INTERNAL_ERROR" else 1

        if args.command is not None and args.model_preview:
            preview_data = app.command_service.model_preview_only(
                args.command,
                input_source=InputSource.CLI_ONESHOT,
            )
            if args.json:
                import json

                out.write(json.dumps(preview_data, indent=2, ensure_ascii=False) + "\n")
            else:
                rd = preview_data["routing_decision"]
                inf = preview_data.get("model_inference") or {}
                out.write(
                    f"PREVIEW > used_model={preview_data['used_model']} "
                    f"status={rd.get('status')} tool_execution_performed=False\n"
                )
                if inf:
                    out.write(
                        f"Model: {inf.get('generated_text') or inf.get('message') or inf.get('status')}\n"
                    )
                else:
                    out.write(f"Route: {rd.get('message')}\n")
            if preview_data["used_model"] or preview_data["routing_decision"].get("status") != "FALLBACK_REQUIRED":
                return 0
            return 1

        if args.command is not None and args.plan_only:
            plan_data = app.command_service.plan_only(
                args.command,
                input_source=InputSource.CLI_ONESHOT,
            )
            if args.json:
                import json

                out.write(json.dumps(plan_data, indent=2, ensure_ascii=False) + "\n")
            else:
                rd = plan_data["routing_decision"]
                pr = plan_data.get("planner_result") or {}
                out.write(
                    f"PLAN > used_model={plan_data['used_model']} "
                    f"route_status={rd.get('status')} tool_execution_performed=False\n"
                )
                if pr:
                    out.write(
                        f"Status: {pr.get('status')} | Proposal: {pr.get('proposal')}\n"
                        f"Message: {pr.get('message')}\n"
                    )
                else:
                    out.write(f"Route: {rd.get('message')}\n")
            pr_obj = plan_data.get("planner_result")
            if pr_obj is None:
                return 0 if plan_data["routing_decision"].get("status") != "INTERNAL_ERROR" else 1
            return 0 if pr_obj.get("ok") else 1

        if args.command is not None:
            result = app.command_service.process_text(
                args.command,
                input_source=InputSource.CLI_ONESHOT,
            )
            if args.json:
                out.write(format_result_json(result) + "\n")
            else:
                use_color = False if args.no_color else out.isatty()
                out.write(format_result_text(result, use_color=use_color) + "\n")

            if result.status in {CommandResultStatus.SUCCESS, CommandResultStatus.WARNING}:
                return 0
            return 1

        # Interactive shell mode
        shell = InteractiveShell(
            app,
            input_stream=input_stream,
            output_stream=out,
            show_banner=False if args.no_banner else None,
            use_color=False if args.no_color else None,
        )
        return shell.run()
    except KeyboardInterrupt:
        print("\nInterrupted.", file=sys.stderr)
        return 130
    finally:
        app.shutdown()
