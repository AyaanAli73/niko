"""Inspector for Part 5.3 model-eligible tool catalog and deterministic candidate selection."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from jarvis_lite.brain.planning.catalog_selector import CandidateSelector  # noqa: E402
from jarvis_lite.brain.planning.tool_catalog import ToolCatalogBuilder  # noqa: E402
from jarvis_lite.config.manager import ConfigurationManager  # noqa: E402
from jarvis_lite.config.paths import resolve_project_root  # noqa: E402
from jarvis_lite.tools.catalog import register_builtin_tools  # noqa: E402
from jarvis_lite.tools.registry import ToolRegistry  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Inspect Part 5.3 AI compact tool catalog & candidate selector.")
    parser.add_argument("--list", action="store_true", help="List all eligible operational tools.")
    parser.add_argument("--eligible", action="store_true", help="Include availability/exclusion summary.")
    parser.add_argument("--category", type=str, default=None, help="Filter by tool category (e.g. audio, application).")
    parser.add_argument("--for-text", type=str, default=None, help="Simulate candidate selection for input text.")
    parser.add_argument("--json", action="store_true", help="Output JSON.")
    args = parser.parse_args(argv)

    root = resolve_project_root()
    cfg = ConfigurationManager(project_root=root).load().config
    treg = ToolRegistry()
    register_builtin_tools(treg, finalize=True)

    cat_builder = ToolCatalogBuilder(treg, cfg)
    out: dict[str, Any]
    if args.for_text:
        selector = CandidateSelector(tool_registry=treg, config=cfg)
        cands, snapshot = selector.select_candidates(user_text=args.for_text, request_id="inspect-cli")
        out = {
            "input_text": args.for_text,
            "candidate_count": len(cands),
            "candidates": [c.to_dict() for c in cands],
            "catalog_snapshot": snapshot.to_dict(),
        }
    elif args.category:
        entries = cat_builder.build_eligible_entries(category=args.category.upper(), only_operational=True)
        out = {"category": args.category.upper(), "count": len(entries), "tools": [e.to_dict() for e in entries]}
    else:
        out = cat_builder.inspect_catalog_summary(only_operational=True)

    if args.json:
        print(json.dumps(out, indent=2, ensure_ascii=False))
    else:
        if args.for_text:
            print(f"Input: {args.for_text} -> selected {out['candidate_count']} tools: {out['catalog_snapshot']['selected_tool_ids']}")
        elif args.category:
            print(f"Category {out['category']} ({out['count']} eligible operational tools):")
            for t in out["tools"]:
                print(f" - {t['tool_id']}: {t['short_description']}")
        else:
            print(f"Total registered={out['total_registered_tools']}, Eligible operational={out['eligible_operational'] if 'eligible_operational' in out else out['eligible_count']}, Excluded={out['excluded_count']}")
            for t in out["tools"]:
                print(f" - {t['tool_id']} ({t['category']}): {t['short_description']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
