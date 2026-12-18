"""CLI runner evaluating JARVIS Lite rules-only, hybrid, diagnostic, and paired comparisons."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from jarvis_lite.brain.evaluation.corpus_loader import VALID_SPLITS  # noqa: E402
from jarvis_lite.brain.evaluation.evaluation_runner import run_evaluation_suite  # noqa: E402
from jarvis_lite.brain.evaluation.models import EvaluationScope  # noqa: E402
from jarvis_lite.config.paths import resolve_project_root  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Evaluate JARVIS Lite Phase 05 routing & planner intelligence.")
    parser.add_argument("--mode", choices=["rules", "hybrid", "diagnostic", "compare"], default="compare")
    parser.add_argument("--split", choices=list(VALID_SPLITS) + ["all"], default="all")
    scope_grp = parser.add_mutually_exclusive_group()
    scope_grp.add_argument("--quick", action="store_true", help="Bounded quick stratified sample.")
    scope_grp.add_argument("--standard", action="store_true", help="Balanced stratified sample.")
    scope_grp.add_argument("--full", action="store_true", help="Full applicable split corpus.")
    parser.add_argument("--language", choices=["en", "hi", "hinglish"], default=None)
    parser.add_argument("--domain", default=None)
    parser.add_argument("--real-model", action="store_true", help="Explicitly allow live local Qwen inference.")
    parser.add_argument("--save-report", action="store_true", help="Persist JSON, Markdown, and CSV under data/evaluations/.")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    scope = (
        EvaluationScope.FULL
        if args.full
        else (EvaluationScope.STANDARD if args.standard else EvaluationScope.QUICK)
    )
    splits = VALID_SPLITS if args.split == "all" else (args.split,)

    report = run_evaluation_suite(
        project_root=resolve_project_root(),
        mode=args.mode,
        splits=splits,
        scope=scope,
        language=args.language,
        domain=args.domain,
        use_real_model=bool(args.real_model),
        save_report=bool(args.save_report),
    )

    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        print("==============================================")
        print("  JARVIS LITE - INTELLIGENCE EVALUATION")
        print("==============================================")
        print(f"Mode / Scope : {report['evaluation_mode']} / {report['evaluation_scope']}")
        print(f"Dataset Hash : {report['dataset_hash'][:16]}...")
        print(f"Cases Eval   : {report['completed_cases']}")
        print(f"Real Model   : {report['model_metadata']['real_model_executed']}")
        print(f"Summary      : {report['summary']}")
        print(f"Invalid Prop : {report['invalid_output_evaluation']['rejected_count']}/{report['invalid_output_evaluation']['total_cases']} rejected")
        print(f"Dialogue Ctx : {report['dialogue_context_evaluation']['context_accuracy']}")
        if report.get("saved_artifacts"):
            print(f"Saved Files  : {report['saved_artifacts']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
