"""Read-only CLI for inspecting registered JARVIS tools, schemas, permissions, and availability."""

from __future__ import annotations

import argparse
import json

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.tools.availability import evaluate_tool_availability
from jarvis_lite.tools.catalog import register_builtin_tools
from jarvis_lite.tools.registry import ToolRegistry
from jarvis_lite.tools.schema_export import export_catalog, export_tool_schema


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m scripts.inspect_tools",
        description="Inspect registered automation and diagnostic tools cleanly (read-only).",
    )
    parser.add_argument("--list", action="store_true", help="List registered tools.")
    parser.add_argument("--available", action="store_true", help="Show only currently available tools.")
    parser.add_argument("--category", type=str, default=None, help="Filter by ToolCategory.")
    parser.add_argument("--tool", type=str, default=None, help="Inspect one specific tool_id in detail.")
    parser.add_argument("--json", action="store_true", help="Emit machine-readable JSON only.")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return int(exc.code) if isinstance(exc.code, int) and exc.code == 0 else 2

    cfg = ConfigurationManager().load().config
    reg = ToolRegistry()
    register_builtin_tools(reg, finalize=True)

    if args.tool:
        detail = export_tool_schema(reg, args.tool, config=cfg, compact=False)
        if detail is None:
            print(f"Error: Unknown tool '{args.tool}'.")
            return 1
        if args.json:
            print(json.dumps(detail, indent=2, ensure_ascii=False))
        else:
            print(f"Tool: {detail['tool_id']} ({detail['display_name']})")
            print(f"  Category: {detail['category']} | Risk: {detail['risk_level']} | Dry-run: {detail['supports_dry_run']}")
            print(f"  Description: {detail['description']}")
            print(f"  Availability: {detail['availability']['state_label']} — {detail['availability']['reason']}")
            print(f"  Permissions: {', '.join(detail['required_permissions'])}")
            print(f"  Timeout: {detail['timeout_policy']} | Verification: {detail['verification_policy']}")
            print(f"  Arguments: {json.dumps(detail['arguments'], indent=2)}")
        return 0

    try:
        cat_payload = export_catalog(
            reg,
            config=cfg,
            category=args.category,
            only_available=args.available,
            compact=False,
        )
    except ValueError as exc:
        print(f"Error: Invalid category '{args.category}': {exc}")
        return 2

    if args.json:
        print(json.dumps(cat_payload, indent=2, ensure_ascii=False))
        return 0

    all_tools = reg.list_tools()
    avail_tools = reg.list_available_tools(config=cfg)
    print(f"Registered Tools: {len(all_tools)} | Operational/Available: {len(avail_tools)} | Showing: {cat_payload['count']}")
    for entry in cat_payload["tools"]:
        avail_st = entry["availability"]["state_label"]
        print(
            f"  - {entry['tool_id']:<26} | {entry['category']:<18} | "
            f"{entry['risk_level']:<17} | {avail_st}"
        )
    # Explicitly note evaluate_tool_availability exists and never executes handlers
    _ = evaluate_tool_availability
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
