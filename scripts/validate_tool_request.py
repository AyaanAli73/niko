"""Read-only validator CLI for JSON ToolRequests (strict parsing, schema & policy check)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.tools.catalog import register_builtin_tools
from jarvis_lite.tools.context import create_trusted_context
from jarvis_lite.tools.contracts import TrustedInputSource, parse_tool_request_json
from jarvis_lite.tools.errors import ToolError
from jarvis_lite.tools.executor import ToolExecutor
from jarvis_lite.tools.registry import ToolRegistry
from jarvis_lite.tools.schemas import redact_sensitive_arguments


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m scripts.validate_tool_request",
        description="Strictly validate a JSON ToolRequest without executing its handler.",
    )
    parser.add_argument("--file", type=str, default=None, help="Path to JSON ToolRequest file.")
    parser.add_argument("--stdin", action="store_true", help="Read JSON request from standard input.")
    parser.add_argument("--json", action="store_true", help="Emit structured JSON validation result.")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return int(exc.code) if isinstance(exc.code, int) and exc.code == 0 else 2

    if args.file:
        p = Path(args.file)
        if not p.is_file():
            print(f"Error: File not found: {p}", file=sys.stderr)
            return 2
        raw_text = p.read_text(encoding="utf-8")
    elif args.stdin:
        raw_text = sys.stdin.read()
    else:
        parser.print_help()
        return 2

    snap = ConfigurationManager().load()
    cfg = snap.config
    reg = ToolRegistry()
    register_builtin_tools(reg, finalize=True)
    executor = ToolExecutor(reg)
    ctx = create_trusted_context(
        session_id="validator-cli",
        input_source=TrustedInputSource.CLI_ONESHOT,
        config_snapshot=snap,
    )

    try:
        req = parse_tool_request_json(
            raw_text,
            max_bytes=cfg.tools.max_request_bytes,
            max_depth=cfg.tools.max_json_depth,
        )
        defn, validated = executor.validate(req, ctx)
        safe_args = redact_sensitive_arguments(defn.input_schema, validated)
        out = {
            "valid": True,
            "tool_id": defn.tool_id,
            "dry_run": req.dry_run,
            "validated_arguments": safe_args,
            "risk_level": defn.risk_level.value,
            "confirmation_policy": defn.confirmation_policy.to_dict(),
        }
        if args.json:
            print(json.dumps(out, indent=2, ensure_ascii=False))
        else:
            print(f"VALID ToolRequest: tool_id={defn.tool_id} risk={defn.risk_level.value} args={safe_args}")
        return 0
    except ToolError as exc:
        out = {
            "valid": False,
            "error_code": exc.error_code,
            "message": str(exc),
        }
        if args.json:
            print(json.dumps(out, indent=2, ensure_ascii=False))
        else:
            print(f"INVALID ToolRequest [{exc.error_code}]: {exc}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
