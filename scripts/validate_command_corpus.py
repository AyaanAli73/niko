"""CLI utility validating Phase 05 single-turn, invalid-output, and dialogue corpora + split isolation."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from jarvis_lite.brain.evaluation.corpus_loader import (  # noqa: E402
    VALID_SPLITS,
    load_dialogue_corpus,
    load_invalid_proposals_corpus,
    load_split_corpus,
)
from jarvis_lite.brain.evaluation.corpus_validator import (  # noqa: E402
    validate_dialogue_corpus,
    validate_invalid_proposals,
    validate_single_turn_corpus,
)
from jarvis_lite.brain.evaluation.dataset_split import verify_split_isolation  # noqa: E402
from jarvis_lite.config.paths import resolve_project_root  # noqa: E402
from jarvis_lite.tools.catalog import register_builtin_tools  # noqa: E402
from jarvis_lite.tools.registry import ToolRegistry  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate JARVIS Lite Phase 05 evaluation corpora.")
    parser.add_argument("--all", action="store_true", help="Validate single-turn splits, invalid proposals, and dialogue corpus.")
    parser.add_argument("--split", choices=list(VALID_SPLITS), default=None, help="Inspect specific split.")
    parser.add_argument("--coverage", action="store_true", help="Include domain/locale/decision breakdowns.")
    parser.add_argument("--json", action="store_true", help="Emit JSON output.")
    args = parser.parse_args(argv)

    root = resolve_project_root()
    treg = ToolRegistry()
    register_builtin_tools(treg, finalize=True)

    splits = (args.split,) if args.split else VALID_SPLITS
    recs, ds_hash = load_split_corpus(root, splits=splits)
    single_val = validate_single_turn_corpus(recs, tool_registry=treg)
    iso = verify_split_isolation(recs) if not args.split else {"isolated": True, "errors": [], "note": "Single-split filter."}

    inv_cases, inv_hash = load_invalid_proposals_corpus(root)
    inv_val = validate_invalid_proposals(inv_cases)

    dlg_cases, dlg_hash = load_dialogue_corpus(root)
    dlg_val = validate_dialogue_corpus(dlg_cases)

    all_ok = bool(single_val["valid"] and iso["isolated"] and inv_val["valid"] and dlg_val["valid"])
    out: dict[str, Any] = {
        "valid": all_ok,
        "dataset_hash": ds_hash,
        "invalid_corpus_hash": inv_hash,
        "dialogue_corpus_hash": dlg_hash,
        "single_turn": single_val if args.coverage else {"valid": single_val["valid"], "total_cases": single_val["total_cases"], "by_split": single_val["by_split"], "by_locale": single_val["by_locale"]},
        "split_isolation": iso,
        "invalid_proposals": inv_val if args.coverage else {"valid": inv_val["valid"], "total_cases": inv_val["total_cases"]},
        "dialogue": dlg_val if args.coverage else {"valid": dlg_val["valid"], "total_cases": dlg_val["total_cases"], "requires_part_5_4_cases": dlg_val["requires_part_5_4_cases"]},
    }

    if args.json:
        print(json.dumps(out, indent=2, ensure_ascii=False))
    else:
        print(f"Corpus Valid : {all_ok}")
        print(f"Single-Turn  : {single_val['total_cases']} ({single_val['by_split']}, locales={single_val['by_locale']})")
        print(f"Split Isolated: {iso['isolated']}")
        print(f"Invalid Prop : {inv_val['total_cases']}")
        print(f"Dialogue     : {dlg_val['total_cases']} (Part 5.4 blocked: {dlg_val['requires_part_5_4_cases']})")
    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
