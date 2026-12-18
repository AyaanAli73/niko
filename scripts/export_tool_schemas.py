"""Export machine-readable JARVIS tool schemas for tooling and future offline AI planning."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.tools.catalog import register_builtin_tools
from jarvis_lite.tools.registry import ToolRegistry
from jarvis_lite.tools.schema_export import export_catalog, save_exported_schemas


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m scripts.export_tool_schemas",
        description="Export tool schemas as clean JSON (no callables, secrets, or tokens).",
    )
    parser.add_argument("--category", type=str, default=None, help="Filter by ToolCategory.")
    parser.add_argument("--available", action="store_true", help="Export only available tools.")
    parser.add_argument("--compact", action="store_true", help="Emit compact descriptors for small-context models.")
    parser.add_argument("--output", type=str, default=None, help="Optional file path to save schema JSON.")
    parser.add_argument("--json", action="store_true", help="Emit JSON output to stdout.")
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

    try:
        payload = export_catalog(
            reg,
            config=cfg,
            category=args.category,
            only_available=args.available,
            compact=args.compact,
        )
    except ValueError as exc:
        print(f"Error: {exc}")
        return 2

    if args.output:
        saved = save_exported_schemas(payload, Path(args.output))
        if not args.json:
            print(f"Exported {payload['count']} tool schemas to {saved}")

    if args.json or not args.output:
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
