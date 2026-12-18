"""Routing-only command inspection CLI (never executes any desktop or filesystem tools)."""

from __future__ import annotations

import argparse
import json
import sys

from jarvis_lite.brain.models import RoutingRequest
from jarvis_lite.brain.router import BrainRouter
from jarvis_lite.commands.handlers import register_builtin_commands
from jarvis_lite.commands.registry import CommandRegistry
from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.tools.catalog import register_builtin_tools
from jarvis_lite.tools.registry import ToolRegistry


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m scripts.test_command_routing",
        description="Test Phase 05 Part 5.1 command routing on a single utterance without executing tools.",
    )
    parser.add_argument("--text", type=str, required=True, help="Raw user utterance to route.")
    parser.add_argument("--dry-run", action="store_true", help="Mark RoutingRequest with dry_run=True.")
    parser.add_argument("--json", action="store_true", help="Emit full RoutingDecision JSON.")
    args = parser.parse_args(argv)

    cfg = ConfigurationManager().load().config
    treg = ToolRegistry()
    register_builtin_tools(treg, finalize=True)
    creg = CommandRegistry()
    register_builtin_commands(creg)
    router = BrainRouter(tool_registry=treg, command_registry=creg, config=cfg)

    decision = router.route(RoutingRequest(original_text=args.text, dry_run=args.dry_run))
    if args.json:
        print(json.dumps(decision.to_dict(), indent=2, ensure_ascii=False))
    else:
        prop = decision.tool_proposal
        print(
            f"status={decision.status.value} route_type={decision.route_type.value} "
            f"intent={decision.intent_id} rule={decision.matched_rule_id} "
            f"tool={prop.tool_id if prop else decision.existing_command_id} "
            f"args={prop.arguments if prop else {}} duration_ms={decision.duration_ms} executed={decision.executed}"
        )
        print(f"message: {decision.message}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
