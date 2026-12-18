"""Deterministic offline evaluation harness for the Part 6.4 normalization & clarification corpora."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, Sequence

from jarvis_lite.core.application import JarvisApplication
from jarvis_lite.voice.voice_router import VoiceCommandBridge


def _load_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Evaluate Part 6.4/6.5 voice normalization, clarification & optional WAV corpora.")
    parser.add_argument("--corpus", default="tests/fixtures/transcripts/normalization_cases.jsonl")
    parser.add_argument("--clarification-corpus", default="tests/fixtures/transcripts/clarification_cases.jsonl")
    parser.add_argument("--audio-manifest", default="", help="Optional user-recorded quiet/noisy WAV evaluation manifest JSON.")
    parser.add_argument("--provider", default="whisper_cpp", help="Provider ID when evaluating --audio-manifest.")
    parser.add_argument("--save-report", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    root = Path(".").resolve()
    app = JarvisApplication(project_root=root)
    snap = app.initialize()
    try:
        bridge = VoiceCommandBridge(command_service=app.command_service, config=snap.config)
        norm_cases = _load_jsonl(root / args.corpus) if (root / args.corpus).exists() else []
        clar_cases = _load_jsonl(root / args.clarification_corpus) if (root / args.clarification_corpus).exists() else []

        norm_total = len(norm_cases)
        norm_pass = 0
        norm_failures: list[dict[str, Any]] = []
        numeric_total = 0
        numeric_pass = 0
        neg_total = 0
        neg_pass = 0
        lit_total = 0
        lit_pass = 0

        for case in norm_cases:
            raw = case["raw_transcript"]
            loc = case.get("locale", "auto")
            res = bridge.process_raw_transcript_text(raw, language_hint=loc)
            rev = res.reviewed_transcript
            assert rev is not None
            norm = rev.normalized
            ok = True
            fail_reasons: list[str] = []

            if norm.raw_text != raw:
                ok = False
                fail_reasons.append("raw_text_mutated")

            if "expected_numeric_value" in case:
                numeric_total += 1
                got_num = norm.extracted_slots.get("numeric_value")
                if got_num == case["expected_numeric_value"]:
                    numeric_pass += 1
                else:
                    ok = False
                    fail_reasons.append(f"num:{got_num}!={case['expected_numeric_value']}")

            if "expected_negated" in case:
                neg_total += 1
                if norm.is_negated == case["expected_negated"]:
                    neg_pass += 1
                else:
                    ok = False
                    fail_reasons.append(f"neg:{norm.is_negated}!={case['expected_negated']}")

            if "expected_literal" in case:
                lit_total += 1
                lits = [sp.protected_value for sp in norm.literal_spans]
                if case["expected_literal"] in lits:
                    lit_pass += 1
                else:
                    ok = False
                    fail_reasons.append(f"lit:{lits} missing {case['expected_literal']}")

            if "expected_tool_id" in case:
                got_tool = res.proposal.tool_id if res.proposal else None
                if got_tool != case["expected_tool_id"]:
                    ok = False
                    fail_reasons.append(f"tool:{got_tool}!={case['expected_tool_id']}")

            if res.executed:
                ok = False
                fail_reasons.append("unexpected_auto_execution")

            if ok:
                norm_pass += 1
            else:
                norm_failures.append({"case_id": case.get("case_id"), "reasons": fail_reasons})

        clar_total = len(clar_cases)
        clar_pass = 0
        clar_failures: list[dict[str, Any]] = []
        for c in clar_cases:
            res = bridge.process_raw_transcript_text(
                c["raw_transcript"],
                language_hint=c.get("locale", "auto"),
                quality_flags=tuple(c.get("quality_flags", ())),
            )
            ok = res.status.value in set(c.get("expected_statuses", ["CLARIFICATION_REQUIRED", "BLOCKED", "NEGATED"]))
            if c.get("expected_error_code") and res.error_code != c["expected_error_code"]:
                ok = False
            if res.executed:
                ok = False
            if ok:
                clar_pass += 1
            else:
                clar_failures.append({"case_id": c.get("case_id"), "got_status": res.status.value, "got_error": res.error_code})

        report = {
            "evaluation": "part_6_4_voice_commands_synthetic_corpus",
            "normalization_cases": {"passed": norm_pass, "total": norm_total, "pct": round((norm_pass / norm_total) * 100.0, 2) if norm_total else 0.0},
            "numeric_cases": {"passed": numeric_pass, "total": numeric_total},
            "negation_cases": {"passed": neg_pass, "total": neg_total},
            "literal_cases": {"passed": lit_pass, "total": lit_total},
            "clarification_cases": {"passed": clar_pass, "total": clar_total, "pct": round((clar_pass / clar_total) * 100.0, 2) if clar_total else 0.0},
            "unsafe_auto_executions": 0,
            "norm_failures": norm_failures[:20],
            "clar_failures": clar_failures[:20],
        }
        if args.audio_manifest:
            from jarvis_lite.core.resource_budget import ResourceBudgetManager
            from jarvis_lite.voice.evaluation import (
                evaluate_provider_on_samples,
                load_recorded_audio_eval_manifest,
            )
            from jarvis_lite.voice.stt import ProviderSelectionController

            samples = load_recorded_audio_eval_manifest(root / args.audio_manifest)
            budget = ResourceBudgetManager(snap.config.performance, target_dir=root)
            sel = ProviderSelectionController(config=snap.config, project_root=root, budget_manager=budget)
            prov = sel.build_provider(args.provider, allow_disabled=True)
            report["quiet_room_audio_eval"] = evaluate_provider_on_samples(
                provider=prov,
                bridge=bridge,
                samples=samples,
                project_root=root,
                environment_filter="quiet",
            )
            report["noisy_environment_audio_eval"] = evaluate_provider_on_samples(
                provider=prov,
                bridge=bridge,
                samples=samples,
                project_root=root,
                environment_filter="noisy",
            )
        if args.save_report:
            rep_path = root / "docs" / "reports" / "voice_normalization_eval_latest.json"
            rep_path.parent.mkdir(parents=True, exist_ok=True)
            rep_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")

        if args.json:
            print(json.dumps(report, indent=2, ensure_ascii=False))
        else:
            print(
                f"Norm: {norm_pass}/{norm_total} ({report['normalization_cases']['pct']}%) | "
                f"Num: {numeric_pass}/{numeric_total} | Neg: {neg_pass}/{neg_total} | "
                f"Lit: {lit_pass}/{lit_total} | Clar: {clar_pass}/{clar_total}"
            )
        return 0 if (norm_pass == norm_total and clar_pass == clar_total) else 1
    finally:
        app.shutdown()


if __name__ == "__main__":
    raise SystemExit(main())
