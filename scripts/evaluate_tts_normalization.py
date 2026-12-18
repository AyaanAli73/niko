"""Evaluate Part 7.2 TTS normalization accuracy, critical numeric preservation, & semantic safety."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.config.paths import resolve_project_root
from jarvis_lite.voice.normalizer import ResponseStatusMetadata, SpeechNormalizer


def _load_cases(root: Path, quick: bool, lang_filter: str) -> list[dict[str, Any]]:
    files = ["tests/fixtures/speech/normalization_cases.jsonl"]
    if not quick:
        files.extend(
            [
                "tests/fixtures/speech/pronunciation_cases.jsonl",
                "tests/fixtures/speech/code_switching_cases.jsonl",
            ]
        )
    cases: list[dict[str, Any]] = []
    for rel in files:
        fp = (root / rel).resolve()
        if not fp.is_file():
            continue
        for ln in fp.read_text(encoding="utf-8").splitlines():
            s = ln.strip()
            if not s:
                continue
            item = json.loads(s)
            if lang_filter and lang_filter != str(item.get("language", "")).lower():
                continue
            cases.append(item)
    return cases


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Evaluate deterministic TTS text normalization corpus.")
    parser.add_argument("--quick", action="store_true")
    parser.add_argument("--full", action="store_true")
    parser.add_argument("--language", default="")
    parser.add_argument("--save-report", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    root = resolve_project_root()
    cfg = ConfigurationManager(project_root=root).load().config
    norm = SpeechNormalizer(config=cfg, project_root=root)
    cases = _load_cases(root, bool(args.quick and not args.full), args.language.strip().lower())

    passed = 0
    failed_cases: list[dict[str, Any]] = []
    for case in cases:
        cid = str(case["case_id"])
        src = str(case["source_text"])
        lang = str(case.get("language", "hinglish"))
        strat = str(case.get("strategy", ""))
        meta_raw = case.get("metadata") or {}
        meta = ResponseStatusMetadata(
            date_format_hint=str(meta_raw.get("date_format_hint", "")),
            has_negation=meta_raw.get("has_negation"),
        )
        res = norm.normalize(src, language=lang, strategy_override=strat, metadata=meta)
        ok = res.semantic_preserved and res.original_text == src
        spoken_low = res.speech_ready_text.lower()
        for sub in case.get("expected_contains") or ():
            if str(sub).lower() not in spoken_low:
                ok = False
        for anti in case.get("must_not_contain") or ():
            if str(anti).lower() in spoken_low:
                ok = False
        if "expected_privacy" in case and res.privacy_status.value != case["expected_privacy"]:
            ok = False
        if ok:
            passed += 1
        else:
            failed_cases.append({"case_id": cid, "speech_ready_text": res.speech_ready_text, "warnings": list(res.warnings)})

    report = {
        "evaluation": "phase_07_part_7_2_normalization",
        "total_cases": len(cases),
        "passed": passed,
        "failed": len(failed_cases),
        "accuracy_pct": round((passed / len(cases) * 100.0) if cases else 0.0, 2),
        "failed_cases": failed_cases[:20],
    }
    if args.save_report:
        out_p = root / "docs" / "reports" / "part_7_2_normalization_eval_latest.json"
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(json.dumps(report, indent=2), encoding="utf-8")
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(f"TTS Normalization Eval: {passed}/{len(cases)} passed ({report['accuracy_pct']}%)")
    return 0 if not failed_cases and len(cases) > 0 else 1


if __name__ == "__main__":
    sys.exit(main())
