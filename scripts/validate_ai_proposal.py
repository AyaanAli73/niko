"""Non-executing validator CLI for testing an AIProposal JSON file cleanly against all Part 5.3 guards."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from jarvis_lite.brain.planning.catalog_selector import CandidateSelector  # noqa: E402
from jarvis_lite.brain.planning.proposal_validator import ProposalValidator  # noqa: E402
from jarvis_lite.config.manager import ConfigurationManager  # noqa: E402
from jarvis_lite.config.paths import resolve_project_root  # noqa: E402
from jarvis_lite.tools.catalog import register_builtin_tools  # noqa: E402
from jarvis_lite.tools.registry import ToolRegistry  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate an AIProposal JSON file without executing anything.")
    parser.add_argument("--file", type=str, required=True, help="Path to JSON proposal file.")
    parser.add_argument("--text", type=str, default="Open notepad", help="Simulated user request text for grounding.")
    parser.add_argument("--json", action="store_true", help="Output JSON.")
    args = parser.parse_args(argv)

    p = Path(args.file)
    if not p.is_file():
        print(f"Error: file not found: {p}", file=sys.stderr)
        return 2

    raw_bytes = p.read_bytes()
    root = resolve_project_root()
    cfg = ConfigurationManager(project_root=root).load().config
    treg = ToolRegistry()
    register_builtin_tools(treg, finalize=True)

    selector = CandidateSelector(tool_registry=treg, config=cfg)
    _cands, snapshot = selector.select_candidates(user_text=args.text, request_id="validate-cli", max_tools=8)
    validator = ProposalValidator(tool_registry=treg, config=cfg)
    report = validator.validate_raw_proposal(
        raw_text=raw_bytes,
        user_text=args.text,
        catalog_snapshot=snapshot,
        request_id="validate-cli",
    )
    out = report.to_dict()
    out["executed"] = False
    if args.json:
        print(json.dumps(out, indent=2, ensure_ascii=False))
    else:
        print(f"Valid={report.valid} code={report.error_code} tool={report.tool_id} msg={report.message}")
    return 0 if report.valid else 1


if __name__ == "__main__":
    raise SystemExit(main())
