"""Evaluate Part 7.3 multilingual response templates & semantic fidelity across corpus cases."""

from __future__ import annotations

import argparse
import json
import sys
from typing import Any

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.config.paths import resolve_project_root
from jarvis_lite.responses import ResponseContext, ResponseService
from jarvis_lite.tools.contracts import ActionOutcome, ActionResult, ActionResultStatus


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Evaluate Part 7.3 response template & semantic preservation corpus.")
    parser.add_argument("--save-report", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    root = resolve_project_root()
    cfg = ConfigurationManager(project_root=root).load().config
    svc = ResponseService(config=cfg, project_root=root)

    files = [
        "tests/fixtures/responses/result_cases.jsonl",
        "tests/fixtures/responses/multilingual_cases.jsonl",
        "tests/fixtures/responses/security_cases.jsonl",
    ]
    cases: list[dict[str, Any]] = []
    for rel in files:
        fp = (root / rel).resolve()
        if fp.is_file():
            for ln in fp.read_text(encoding="utf-8").splitlines():
                if ln.strip():
                    cases.append(json.loads(ln))

    passed = 0
    failed: list[dict[str, Any]] = []
    for c in cases:
        sr = c["source_result"]
        ar = ActionResult(
            request_id=str(c["case_id"]),
            tool_id=str(sr.get("tool_id", "general.test")),
            status=ActionResultStatus(str(sr.get("status", "ok"))),
            outcome=ActionOutcome(str(sr.get("outcome", "VERIFIED"))),
            safe_message=str(sr.get("safe_message", "")),
            error_code=sr.get("error_code"),
            observed_state=dict(sr.get("observed_state") or {}),
        )
        ctx = ResponseContext(
            request_id=str(c["case_id"]),
            preferred_language=str(c.get("locale", "hinglish")),
            personality_id=str(c.get("personality", "classic_jarvis")),
            addressing_style=str(c.get("addressing_style", "sir")),
        )
        msg = svc.render_from_action_result(ar, context=ctx, deterministic_variant=0)
        ok = msg.response_kind.value == c["expected_response_kind"]
        low = msg.speech_text.lower()
        for f in c.get("required_facts") or ():
            if str(f).lower() not in low:
                ok = False
        for anti in c.get("prohibited_claims") or ():
            if str(anti).lower() in low:
                ok = False
        if ok:
            passed += 1
        else:
            failed.append({"case_id": c["case_id"], "kind": msg.response_kind.value, "speech_text": msg.speech_text})

    report = {
        "evaluation": "phase_07_part_7_3_responses",
        "total_cases": len(cases),
        "passed": passed,
        "failed": len(failed),
        "accuracy_pct": round((passed / len(cases) * 100.0) if cases else 0.0, 2),
        "failed_cases": failed[:20],
    }
    if args.save_report:
        out = root / "docs" / "reports" / "part_7_3_response_eval_latest.json"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2) if args.json else f"Response Corpus Eval: {passed}/{len(cases)} ({report['accuracy_pct']}%)")
    return 0 if not failed and len(cases) > 0 else 1


if __name__ == "__main__":
    sys.exit(main())
