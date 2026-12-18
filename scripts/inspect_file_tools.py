"""Inspect registered Phase 04 Part 4.1 file tools, schemas, permissions, and availability."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from jarvis_lite.config.manager import ConfigurationManager  # noqa: E402
from jarvis_lite.tools.availability import evaluate_tool_availability  # noqa: E402
from jarvis_lite.tools.catalog import register_builtin_tools  # noqa: E402
from jarvis_lite.tools.registry import ToolRegistry  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Inspect registered JARVIS file search tools.")
    parser.add_argument("--json", action="store_true", help="Output structured JSON.")
    args = parser.parse_args(argv)

    mgr = ConfigurationManager(project_root=PROJECT_ROOT)
    cfg = mgr.load().config
    reg = register_builtin_tools(ToolRegistry(), finalize=True)
    file_tools = [d for d in reg.list_tools() if d.tool_id.startswith("files.")]

    items = []
    for d in file_tools:
        avail = evaluate_tool_availability(d, cfg)
        items.append(
            {
                "tool_id": d.tool_id,
                "display_name": d.display_name,
                "risk_level": d.risk_level.value,
                "required_permissions": list(d.required_permissions),
                "availability": avail.state_label,
                "operational": avail.operational,
                "parameters": list(d.input_schema.property_map().keys()),
            }
        )

    if args.json:
        print(json.dumps({"count": len(items), "tools": items}, indent=2))
    else:
        print(f"Registered Part 4.1 File Tools ({len(items)}):")
        for item in items:
            print(
                f"  - {item['tool_id']:<26} state={item['availability']:<10} "
                f"risk={item['risk_level']:<10} perms={','.join(item['required_permissions'])}"
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
