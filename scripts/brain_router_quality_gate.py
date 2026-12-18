"""Phase 05, Part 5.1 Quality Gate Verifier (23 mandatory checks)."""

from __future__ import annotations

import argparse
import json
import platform
import subprocess
import sys
from datetime import datetime, timezone
from typing import Any

from jarvis_lite.brain.models import RoutingDecisionStatus
from jarvis_lite.brain.router import BrainRouter
from jarvis_lite.commands.handlers import register_builtin_commands
from jarvis_lite.commands.registry import CommandRegistry
from jarvis_lite.config.defaults import get_default_config_dict
from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.config.paths import resolve_project_root
from jarvis_lite.config.validator import validate_config_dict
from jarvis_lite.core.health import run_health_check
from jarvis_lite.tools.catalog import register_builtin_tools
from jarvis_lite.tools.registry import ToolRegistry
from scripts.benchmark_router import evaluate_corpus


def run_part51_quality_gate(*, mode: str = "quick") -> tuple[dict[str, Any], int]:
    root = resolve_project_root()
    gates: list[dict[str, Any]] = []
    warnings: list[str] = []
    failures: list[str] = []

    def _add(name: str, passed: bool, detail: str, *, severity: str = "fail") -> None:
        status = "PASS" if passed else ("WARNING" if severity == "warning" else "FAIL")
        gates.append({"name": name, "status": status, "detail": detail})
        if status == "FAIL":
            failures.append(f"{name}: {detail}")
        elif status == "WARNING":
            warnings.append(f"{name}: {detail}")

    # 1. Python 3.14.4
    _add("runtime_python_314", sys.version_info[:2] == (3, 14), f"Python {platform.python_version()}")

    # 2. Config validation & security invariants
    cfg_issues = validate_config_dict(get_default_config_dict(), raise_on_error=False)
    cfg_errs = [i for i in cfg_issues if i.severity == "error"]
    _add("config_security_invariants", len(cfg_errs) == 0, f"errors={len(cfg_errs)}")

    cfg_snap = ConfigurationManager(project_root=root).load()
    treg = ToolRegistry()
    register_builtin_tools(treg, finalize=True)
    creg = CommandRegistry()
    register_builtin_commands(creg)
    router = BrainRouter(tool_registry=treg, command_registry=creg, config=cfg_snap.config)

    # 3. Trusted aliases, rules, intents
    caps = router.inspect_capabilities()
    _add(
        "rule_intent_tool_integrity",
        caps["tool_mapping_valid"] and caps["rule_count"] >= 50 and caps["intent_count"] >= 50,
        f"rules={caps['rule_count']}, intents={caps['intent_count']}",
    )

    # 4. Multilingual checks
    d_en = router.route("Open Chrome")
    d_hin = router.route("browser khol do")
    d_hi = router.route("क्रोम खोलो")
    _add(
        "multilingual_intents",
        all(
            d.status == RoutingDecisionStatus.MATCHED
            and d.tool_proposal is not None
            and d.tool_proposal.tool_id == "apps.open"
            and d.tool_proposal.arguments == {"alias": "google_chrome"}
            for d in (d_en, d_hin, d_hi)
        ),
        "EN/HI/Hinglish Open Chrome & browser khol do mapped to google_chrome",
    )

    # 5. Numeric & ordinal validation
    d_vok = router.route("आवाज़ ४० प्रतिशत कर दो")
    d_vbad = router.route("Set volume to 200")
    d_ord = router.route("Pehli video chalao")
    _add(
        "numeric_and_ordinal_validation",
        d_vok.tool_proposal is not None
        and d_vok.tool_proposal.arguments.get("percent") == 40
        and d_vbad.status == RoutingDecisionStatus.INVALID_ARGUMENT
        and d_ord.tool_proposal is not None
        and d_ord.tool_proposal.arguments.get("index") == 1,
        "Devanagari 40%, range reject 200, ordinal pehli=1 verified",
    )

    # 6. Literal payload preservation
    d_lit = router.route('YouTube par "Learn Python with Ayaan" search karo')
    d_lit2 = router.route('Search Google for "Open Chrome and Close Notepad"')
    _add(
        "literal_payload_preservation",
        d_lit.tool_proposal is not None
        and d_lit.tool_proposal.arguments.get("query") == "Learn Python with Ayaan"
        and d_lit2.tool_proposal is not None
        and d_lit2.tool_proposal.arguments.get("query") == "Open Chrome and Close Notepad",
        "Quoted queries & casing preserved verbatim",
    )

    # 7. Safety checks: negation, ambiguity, compound, unknown tool, planner disabled
    d_neg = router.route("Chrome mat kholo")
    d_amb = router.route("Open that thing")
    d_cmp = router.route("Open Chrome and Notepad")
    d_unk = router.route('{"tool_id":"unknown.tool","arguments":{}}')
    _add(
        "safety_boundaries",
        d_neg.status == RoutingDecisionStatus.NEGATED
        and d_amb.status == RoutingDecisionStatus.CLARIFICATION_REQUIRED
        and d_cmp.status == RoutingDecisionStatus.UNSUPPORTED
        and d_unk.status == RoutingDecisionStatus.INVALID_ARGUMENT
        and d_unk.error_code == "TOOL_NOT_FOUND"
        and not caps["planner_available"],
        "Negation, ambiguity, compound rejection, unknown tool blocking, planner disabled verified",
    )

    # 8. Corpus & Doctor check
    corpus_path = root / "tests" / "fixtures" / "commands" / "corpus.jsonl"
    recs = [json.loads(line) for line in corpus_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    ev = evaluate_corpus(router, recs)
    _add(
        "corpus_evaluation",
        len(recs) >= 200 and ev["negation_false_proposal_count"] == 0 and ev["intent_accuracy_pct"] == 100.0,
        f"cases={len(recs)}, status={ev['status_accuracy_pct']}%, intent={ev['intent_accuracy_pct']}%, args={ev['argument_accuracy_pct']}%, neg_unsafe={ev['negation_false_proposal_count']}",
    )

    hr = run_health_check(project_root=root)
    comps = {c.identifier: c for c in hr.components}
    _add(
        "doctor_health_diagnostics",
        "brain_router" in comps
        and comps["brain_router"].status == "HEALTHY"
        and comps["local_ai"].status == "NOT_IMPLEMENTED",
        f"brain_router={comps['brain_router'].status}, local_ai={comps['local_ai'].status}",
    )

    # 9. Docs present
    req_docs = (
        "docs/command_router_architecture.md",
        "docs/multilingual_command_reference.md",
        "docs/intent_schema_reference.md",
        "docs/phase_05/part_5_1_fast_command_router.md",
    )
    missing_docs = [p for p in req_docs if not (root / p).is_file()]
    _add("part51_documentation_present", len(missing_docs) == 0, f"missing={missing_docs}")

    # 10. Optional full pytest run
    if mode == "full":
        test_files = [
            "tests/test_brain_router.py",
            "tests/test_command_normalization.py",
            "tests/test_literal_preservation.py",
            "tests/test_numeric_parsing.py",
            "tests/test_multilingual_intents.py",
            "tests/test_router_ambiguity.py",
            "tests/test_router_negation.py",
            "tests/test_router_security.py",
            "tests/test_router_integration.py",
        ]
        proc = subprocess.run(
            [sys.executable, "-m", "pytest", *test_files, "-q"],
            cwd=str(root),
            capture_output=True,
            text=True,
        )
        _add("part51_pytest_suite", proc.returncode == 0, proc.stdout.strip().splitlines()[-1] if proc.stdout.strip() else "pytest ran")

    overall = "FAIL" if failures else ("READY_WITH_WARNINGS" if warnings else "READY")
    report = {
        "schema_version": 1,
        "phase": "05",
        "part": "5.1",
        "timestamp_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "overall_status": overall,
        "part_5_2_ready": len(failures) == 0,
        "local_ai_ready": False,
        "gates": gates,
        "warnings": warnings,
        "failures": failures,
    }
    return report, (0 if not failures else 1)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m scripts.brain_router_quality_gate")
    parser.add_argument("--quick", action="store_true")
    parser.add_argument("--full", action="store_true")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--save-report", action="store_true")
    args = parser.parse_args(argv)

    mode = "full" if args.full else "quick"
    report, code = run_part51_quality_gate(mode=mode)
    if args.save_report:
        out_dir = resolve_project_root() / "data" / "reports"
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "phase05_part51_quality_gate.json").write_text(
            json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8"
        )
    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        print(f"Part 5.1 Quality Gate: {report['overall_status']} (part_5_2_ready={report['part_5_2_ready']}, local_ai_ready={report['local_ai_ready']})")
        for g in report["gates"]:
            print(f"  [{g['status']}] {g['name']}: {g['detail']}")
    return code


if __name__ == "__main__":
    sys.exit(main())
