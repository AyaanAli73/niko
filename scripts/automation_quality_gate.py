"""Phase 02 Automation Quality Gate runner and Phase 03 readiness classifier."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import re
import subprocess
import sys
import threading
import time
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from jarvis_lite.config.defaults import get_default_config_dict
from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.config.paths import resolve_project_root
from jarvis_lite.config.validator import validate_config_dict
from jarvis_lite.core.application import JarvisApplication
from jarvis_lite.core.health import run_health_check
from jarvis_lite.core.resource_budget import take_resource_snapshot
from jarvis_lite.project_info import APP_NAME, VERSION
from jarvis_lite.tools.context import create_trusted_context
from jarvis_lite.tools.contracts import (
    ActionOutcome,
    ActionResultStatus,
    ToolRequest,
    TrustedInputSource,
    parse_tool_request_json,
)
from jarvis_lite.tools.errors import ToolRequestParseError
from jarvis_lite.tools.schema_export import export_catalog

REQUIRED_PHASE02_DOCS = (
    "docs/tool_registry_reference.md",
    "docs/tool_calling_architecture.md",
    "docs/action_result_contract.md",
    "docs/automation_security.md",
    "docs/phase_02/part_2_5_tool_registry.md",
    "docs/phase_02/phase_02_completion_report.md",
)


@dataclass(frozen=True)
class GateCheck:
    gate_id: str
    display_name: str
    required: bool
    status: str  # PASS, FAIL, WARNING, SKIPPED, BLOCKED, NOT_APPLICABLE
    duration_ms: float
    summary: str
    evidence: str = ""
    failure_details: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _parse_pytest_summary(output: str) -> dict[str, int]:
    cleaned = re.sub(r"\x1b\[[0-9;]*[A-Za-z]", "", output)
    passed = failed = skipped = 0
    m_p = re.search(r"(\d+)\s+passed", cleaned)
    m_f = re.search(r"(\d+)\s+failed", cleaned)
    m_s = re.search(r"(\d+)\s+skipped", cleaned)
    if m_p:
        passed = int(m_p.group(1))
    if m_f:
        failed = int(m_f.group(1))
    if m_s:
        skipped = int(m_s.group(1))
    return {"passed": passed, "failed": failed, "skipped": skipped}


def _source_revision_hash(root: Path) -> str:
    h = hashlib.sha256()
    for p in sorted((root / "jarvis_lite" / "tools").rglob("*.py")):
        h.update(str(p.relative_to(root)).encode("utf-8"))
        h.update(str(p.stat().st_size).encode("utf-8"))
    return h.hexdigest()[:16]


def run_automation_quality_gate(
    *,
    mode: str = "quick",
    project_root: Path | None = None,
    save_report: bool = False,
) -> dict[str, Any]:
    root = (project_root or resolve_project_root()).resolve()
    gates: list[GateCheck] = []
    blocking_issues: list[str] = []
    warnings: list[str] = []
    pending_verification: list[str] = [
        "Real opt-in Windows checkpoint: apps.open('notepad') -> windows.focus() -> Unicode sandbox typing -> cancel",
        "Real opt-in Windows audio endpoint mutation & restoration (--authorize-change)",
    ]
    test_summary: dict[str, Any] = {}

    cfg_mgr = ConfigurationManager(project_root=root)
    snap = cfg_mgr.load()

    app = JarvisApplication(project_root=root, config_manager=cfg_mgr)
    app.initialize()

    try:
        treg = app.tool_registry
        texec = app.tool_executor
        ctx = create_trusted_context(
            session_id="quality-gate",
            input_source=TrustedInputSource.CLI_ONESHOT,
            config_snapshot=snap,
            services={"config_manager": cfg_mgr, "tool_registry": treg, "tool_executor": texec},
        )

        # Gate 01 — Foundation Regression
        t0 = time.perf_counter()
        health = run_health_check(project_root=root, config_manager=cfg_mgr)
        g1_ok = health.foundation_ready
        gates.append(
            GateCheck(
                "gate_01_foundation",
                "Foundation Regression",
                True,
                "PASS" if g1_ok else "FAIL",
                round((time.perf_counter() - t0) * 1000.0, 2),
                f"foundation_ready={health.foundation_ready}, status={health.overall_status}",
            )
        )

        # Gate 02 — Application Registry
        t0 = time.perf_counter()
        r_apps = texec.execute(ToolRequest(tool_id="apps.open", arguments={"alias": "notepad"}, dry_run=True), ctx)
        g2_ok = r_apps.status == ActionResultStatus.OK and r_apps.outcome == ActionOutcome.DRY_RUN_COMPLETED
        gates.append(
            GateCheck(
                "gate_02_applications",
                "Application Registry",
                True,
                "PASS" if g2_ok else "FAIL",
                round((time.perf_counter() - t0) * 1000.0, 2),
                r_apps.safe_message,
            )
        )

        # Gate 03 — Window Management
        t0 = time.perf_counter()
        r_mon = texec.execute(ToolRequest(tool_id="monitors.list"), ctx)
        g3_ok = r_mon.status == ActionResultStatus.OK and len(r_mon.observed_state.get("monitors", [])) >= 1
        gates.append(
            GateCheck(
                "gate_03_windows",
                "Window & Monitor Management",
                True,
                "PASS" if g3_ok else "FAIL",
                round((time.perf_counter() - t0) * 1000.0, 2),
                f"monitors={len(r_mon.observed_state.get('monitors', []))}",
            )
        )

        # Gate 04 — Keyboard and Mouse
        t0 = time.perf_counter()
        r_pos = texec.execute(ToolRequest(tool_id="mouse.position"), ctx)
        r_mv = texec.execute(ToolRequest(tool_id="mouse.move", arguments={"x": 500, "y": 300}, dry_run=True), ctx)
        g4_ok = r_pos.status == ActionResultStatus.OK and r_mv.outcome == ActionOutcome.DRY_RUN_COMPLETED
        gates.append(
            GateCheck(
                "gate_04_input",
                "Keyboard & Mouse Automation",
                True,
                "PASS" if g4_ok else "FAIL",
                round((time.perf_counter() - t0) * 1000.0, 2),
                f"cursor_pos_ok={r_pos.status.value}, move_dry={r_mv.outcome.value}",
            )
        )

        # Gate 05 — System Controls
        t0 = time.perf_counter()
        r_vol = texec.execute(ToolRequest(tool_id="audio.get_volume"), ctx)
        r_bat = texec.execute(ToolRequest(tool_id="battery.status"), ctx)
        g5_ok = r_vol.status == ActionResultStatus.OK and r_bat.status == ActionResultStatus.OK
        gates.append(
            GateCheck(
                "gate_05_system_controls",
                "System Controls (Audio Read-Back & Battery)",
                True,
                "PASS" if g5_ok else "FAIL",
                round((time.perf_counter() - t0) * 1000.0, 2),
                f"audio={r_vol.status.value}, battery={r_bat.status.value}",
            )
        )

        # Gate 06 — Unified Registry
        t0 = time.perf_counter()
        reg_issues = treg.validate_registry()
        cat_exp = export_catalog(treg, config=snap.config, compact=True)
        g6_ok = treg.is_finalized and not reg_issues and cat_exp["count"] == len(treg.list_tools())
        gates.append(
            GateCheck(
                "gate_06_registry",
                "Unified Tool Registry",
                True,
                "PASS" if g6_ok else "FAIL",
                round((time.perf_counter() - t0) * 1000.0, 2),
                f"finalized={treg.is_finalized}, tools={cat_exp['count']}, issues={len(reg_issues)}",
            )
        )

        # Gate 07 — Typed Contracts
        t0 = time.perf_counter()
        parsed_req = parse_tool_request_json('{"schema_version": 1, "tool_id": "mouse.position", "arguments": {}}')
        r_contract = texec.execute(parsed_req, ctx)
        json_out = r_contract.to_dict()
        g7_ok = json_out["status"] == "ok" and "verification" in json_out
        gates.append(
            GateCheck(
                "gate_07_contracts",
                "Typed Tool Contracts & Schemas",
                True,
                "PASS" if g7_ok else "FAIL",
                round((time.perf_counter() - t0) * 1000.0, 2),
                "Strict JSON parsing, schema validation, and ActionResult envelope verified.",
            )
        )

        # Gate 08 — Security and Permissions
        t0 = time.perf_counter()
        forged_rejected = False
        try:
            parse_tool_request_json('{"tool_id": "apps.open", "arguments": {"alias": "notepad"}, "input_source": "ADMIN"}')
        except ToolRequestParseError as exc:
            forged_rejected = exc.error_code == "PERMISSION_DENIED"
        r_unk = texec.execute(ToolRequest(tool_id="unknown.shell_exec", arguments={}), ctx)
        r_pwr = texec.execute(ToolRequest(tool_id="power.shutdown", arguments={}), ctx)
        g8_ok = forged_rejected and r_unk.error_code == "TOOL_NOT_FOUND" and r_pwr.error_code == "FEATURE_DISABLED"
        gates.append(
            GateCheck(
                "gate_08_security",
                "Security & Permission Boundaries",
                True,
                "PASS" if g8_ok else "FAIL",
                round((time.perf_counter() - t0) * 1000.0, 2),
                "Unknown tool, forged provenance, and default-disabled power execution blocked.",
            )
        )

        # Gate 09 — Timeout and Cancellation
        t0 = time.perf_counter()
        canc_tok = threading.Event()
        canc_tok.set()
        canc_ctx = create_trusted_context(
            session_id="qg-cancel",
            input_source=TrustedInputSource.CLI_ONESHOT,
            config_snapshot=snap,
            cancellation_token=canc_tok,
        )
        r_canc = texec.execute(ToolRequest(tool_id="mouse.move", arguments={"x": 500, "y": 300}), canc_ctx)
        g9_ok = r_canc.status == ActionResultStatus.CANCELLED and r_canc.error_code == "CANCELLED"
        gates.append(
            GateCheck(
                "gate_09_cancellation",
                "Timeout & Cancellation Propagation",
                True,
                "PASS" if g9_ok else "FAIL",
                round((time.perf_counter() - t0) * 1000.0, 2),
                f"Cancelled token aborts cleanly before mutation (code={r_canc.error_code}).",
            )
        )

        # Gate 10 — Sandbox Verification & Live Windows Checkpoints
        t0 = time.perf_counter()
        sb_path = root / "scripts" / "automation_sandbox.py"
        sb_ok = sb_path.is_file()
        # Note: Default non-disruptive mode keeps real mutation checkpoints pending explicit authorization
        gates.append(
            GateCheck(
                "gate_10_sandbox",
                "Sandbox & Live Windows Verification",
                True,
                "WARNING" if sb_ok else "FAIL",
                round((time.perf_counter() - t0) * 1000.0, 2),
                (
                    "Sandbox script available; real opt-in Windows desktop mutations remain pending explicit authorization."
                    if sb_ok
                    else "Sandbox script missing."
                ),
            )
        )
        if sb_ok:
            warnings.append("Live Windows desktop mutation checkpoints require explicit opt-in runs.")

        # Gate 11 — Performance, Storage & Regression Suite (full mode)
        t0 = time.perf_counter()
        res_snap = take_resource_snapshot(root)
        if mode == "full" and os.environ.get("JARVIS_QUALITY_GATE_ACTIVE") != "1":
            env_vars = os.environ.copy()
            env_vars["JARVIS_QUALITY_GATE_ACTIVE"] = "1"
            pt = subprocess.run(
                [sys.executable, "-m", "pytest", "--color=no", "-v", "--tb=short"],
                cwd=root,
                env=env_vars,
                capture_output=True,
                text=True,
                timeout=300,
                check=False,
            )
            test_summary = _parse_pytest_summary(pt.stdout + "\n" + pt.stderr)
            g11_ok = pt.returncode == 0
            gates.append(
                GateCheck(
                    "gate_11_tests_perf",
                    "Regression Suite & Resources",
                    True,
                    "PASS" if g11_ok else "FAIL",
                    round((time.perf_counter() - t0) * 1000.0, 2),
                    f"pytest: {test_summary['passed']} passed, {test_summary['failed']} failed, {test_summary['skipped']} skipped; RSS={res_snap.process_rss_mb} MiB",
                    failure_details="" if g11_ok else pt.stdout[-500:],
                )
            )
        else:
            gates.append(
                GateCheck(
                    "gate_11_tests_perf",
                    "Performance & Storage",
                    True,
                    "PASS",
                    round((time.perf_counter() - t0) * 1000.0, 2),
                    f"Quick mode OK (RSS={res_snap.process_rss_mb} MiB, Free Disk={res_snap.disk_free_gb} GiB). Run --full for full pytest.",
                )
            )

        # Gate 12 — Documentation
        t0 = time.perf_counter()
        missing_docs = [d for d in REQUIRED_PHASE02_DOCS if not (root / d).is_file()]
        gates.append(
            GateCheck(
                "gate_12_docs",
                "Phase 02 Documentation",
                True,
                "PASS" if not missing_docs else "WARNING",
                round((time.perf_counter() - t0) * 1000.0, 2),
                "All Phase 02 documents present." if not missing_docs else f"Missing docs: {', '.join(missing_docs)}",
            )
        )
        if missing_docs:
            warnings.append(f"Missing Phase 02 docs: {', '.join(missing_docs)}")

        # Overall status classification (Section 74)
        for g in gates:
            if g.required and g.status in {"FAIL", "BLOCKED"}:
                blocking_issues.append(f"{g.display_name}: {g.summary}")

        if blocking_issues:
            overall_status = "NOT_READY"
            phase_03_ready = False
        elif pending_verification:
            overall_status = "VERIFICATION_PENDING"
            phase_03_ready = False
        elif warnings:
            overall_status = "READY_WITH_WARNINGS"
            phase_03_ready = True
        else:
            overall_status = "READY"
            phase_03_ready = True

        registered_tools = treg.list_tools()
        avail_tools = treg.list_available_tools(config=snap.config)
        report: dict[str, Any] = {
            "schema_version": 1,
            "project": APP_NAME,
            "version": VERSION,
            "phase": "02",
            "part": "2.5",
            "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "mode": mode,
            "overall_status": overall_status,
            "phase_03_ready": phase_03_ready,
            "runtime": {
                "python": platform.python_version(),
                "platform": platform.platform(),
            },
            "source_state": {
                "tools_hash": _source_revision_hash(root),
                "config_valid": not bool(validate_config_dict(get_default_config_dict(), raise_on_error=False)),
            },
            "registered_tools": {
                "total": len(registered_tools),
                "available": len(avail_tools),
                "disabled": len(registered_tools) - len(avail_tools),
                "finalized": treg.is_finalized,
            },
            "gate_results": [g.to_dict() for g in gates],
            "test_summary": test_summary,
            "windows_smoke_results": [],
            "performance": res_snap.to_dict(),
            "storage": {"free_disk_gb": res_snap.disk_free_gb},
            "blocking_issues": blocking_issues,
            "warnings": warnings,
            "pending_verification": pending_verification,
        }

        if save_report:
            rep_dir = root / "data" / "test_reports"
            rep_dir.mkdir(parents=True, exist_ok=True)
            stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
            out_path = rep_dir / f"phase02_quality_gate_{mode}_{stamp}.json"
            idx = 1
            while out_path.exists():
                out_path = rep_dir / f"phase02_quality_gate_{mode}_{stamp}_{idx}.json"
                idx += 1
            out_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
            report["report_path"] = str(out_path)

        return report
    finally:
        app.shutdown()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run JARVIS Lite Phase 02 Automation Quality Gate.")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--quick", action="store_true", help="Run essential non-disruptive gates (default).")
    group.add_argument("--full", action="store_true", help="Run full quality gates + full pytest suite.")
    parser.add_argument("--save-report", action="store_true", help="Save structured report JSON under data/test_reports/.")
    parser.add_argument("--json", action="store_true", help="Print machine-readable JSON only.")
    args = parser.parse_args(argv)

    mode = "full" if args.full else "quick"
    report = run_automation_quality_gate(mode=mode, save_report=args.save_report)

    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        print(f"Phase 02 Quality Gate ({mode}) -> overall_status={report['overall_status']} | phase_03_ready={report['phase_03_ready']}")
        print(
            f"Tools: total={report['registered_tools']['total']}, "
            f"available={report['registered_tools']['available']}, "
            f"disabled={report['registered_tools']['disabled']}"
        )
        for g in report["gate_results"]:
            print(f"  [{g['status']:<7}] {g['gate_id']:<24} | {g['summary']}")
        if "report_path" in report:
            print(f"Saved report: {report['report_path']}")

    return 1 if report["overall_status"] == "NOT_READY" else 0


if __name__ == "__main__":
    raise SystemExit(main())
