"""Read-only inspector for Phase 05 Part 5.1 BrainRouter rules, intents, aliases, and capabilities."""

from __future__ import annotations

import argparse
import json
import sys

from jarvis_lite.brain.router import BrainRouter
from jarvis_lite.commands.handlers import register_builtin_commands
from jarvis_lite.commands.registry import CommandRegistry
from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.tools.catalog import register_builtin_tools
from jarvis_lite.tools.registry import ToolRegistry


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m scripts.inspect_router",
        description="Inspect Phase 05 Part 5.1 fast command router without side effects.",
    )
    parser.add_argument("--intents", action="store_true", help="List registered intents and mapped tools.")
    parser.add_argument("--rules", action="store_true", help="List registered deterministic rules.")
    parser.add_argument("--aliases", action="store_true", help="List application, root, provider, and verb aliases.")
    parser.add_argument("--languages", action="store_true", help="Show supported locales and number/ordinal catalogs.")
    parser.add_argument("--capabilities", action="store_true", help="Show router and future-planner availability.")
    parser.add_argument("--json", action="store_true", help="Print JSON output.")
    args = parser.parse_args(argv)

    show_all = not (args.intents or args.rules or args.aliases or args.languages or args.capabilities)

    cfg = ConfigurationManager().load().config
    treg = ToolRegistry()
    register_builtin_tools(treg, finalize=True)
    creg = CommandRegistry()
    register_builtin_commands(creg)
    router = BrainRouter(tool_registry=treg, command_registry=creg, config=cfg)

    report: dict[str, object] = {}
    if show_all or args.capabilities:
        report["capabilities"] = router.inspect_capabilities()
    if show_all or args.languages:
        from jarvis_lite.brain.number_parser import SUPPORTED_NUMBER_WORDS, SUPPORTED_ORDINALS

        report["languages"] = {
            "supported_locales": list(cfg.brain.router.supported_locales),
            "default_locale": cfg.brain.router.default_locale,
            "supported_number_words_count": len(SUPPORTED_NUMBER_WORDS),
            "supported_ordinals_count": len(SUPPORTED_ORDINALS),
        }
    if show_all or args.intents:
        report["intents"] = [i.to_dict() for i in router.intent_catalog.list_intents()]
    if show_all or args.rules:
        report["rules"] = router.rule_registry.summarize()
    if show_all or args.aliases:
        report["aliases"] = router.alias_resolver.list_aliases_summary()

    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        caps = report.get("capabilities")
        if isinstance(caps, dict):
            print(
                f"BrainRouter: enabled={caps['router_enabled']} rules={caps['rule_count']} "
                f"intents={caps['intent_count']} valid={caps['tool_mapping_valid']} "
                f"planner={caps['planner_status']}"
            )
        if "intents" in report:
            print(f"Intents ({len(report['intents'])}):")  # type: ignore[arg-type]
            for it in report["intents"][:20]:  # type: ignore[index]
                print(f"  - {it['intent_id']} -> {it['target_tool_id'] or it['existing_command_id']}")
        if "rules" in report:
            rs = report["rules"]
            print(f"Rules: {rs['enabled_count']}/{rs['count']} enabled")  # type: ignore[index]
    return 0


if __name__ == "__main__":
    sys.exit(main())
