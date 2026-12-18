"""Run Part 8.5 screen-understanding reliability evaluation corpus."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from jarvis_lite.vision.evaluation import evaluate_screen_understanding


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Evaluate Phase 08 screen understanding reliability.")
    parser.add_argument("--quick", action="store_true")
    parser.add_argument("--full", action="store_true")
    parser.add_argument("--backend", type=str, default="all")
    parser.add_argument("--save-report", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    report = evaluate_screen_understanding(quick=bool(args.quick and not args.full))
    if args.save_report:
        out_dir = Path(__file__).resolve().parents[1] / "logs" / "evaluation"
        out_dir.mkdir(parents=True, exist_ok=True)
        out_file = out_dir / "phase_08_screen_evaluation.json"
        out_file.write_text(json.dumps(report, indent=2), encoding="utf-8")
        report["report_path"] = str(out_file)

    print(
        json.dumps(report, indent=2)
        if args.json
        else f"Screen Eval: {report['total_cases']} cases | selection={report['exact_semantic_selection_rate_pct']}% | refusal={report['unsupported_and_ambiguity_refusal_rate_pct']}%"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
