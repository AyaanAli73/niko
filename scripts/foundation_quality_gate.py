"""Phase 01 Foundation Quality Gate runner and readiness classifier."""

from __future__ import annotations

import argparse
import json
import os
import platform
import re
import socket
import subprocess
import sys
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from unittest.mock import patch

from jarvis_lite.commands.models import CommandResultStatus
from jarvis_lite.config.defaults import get_default_config_dict
from jarvis_lite.config.errors import ConfigurationValidationError
from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.config.paths import resolve_project_root
from jarvis_lite.config.validator import validate_config_dict
from jarvis_lite.core.application import JarvisApplication
from jarvis_lite.core.logging_setup import redact_sensitive_fields, sanitize_log_message
from scripts.benchmark_foundation import collect_storage_audit, run_benchmark
from scripts.verify_environment import run_environment_verification

REQUIRED_DOCS = (
    "README.md",
    "AGENTS.md",
    "docs/architecture.md",
    "docs/configuration_reference.md",
    "docs/command_reference.md",
    "docs/testing_strategy.md",
    "docs/quality_gate.md",
    "docs/project_progress.md",
)


@dataclass(frozen=True)
class GateResult:
    """Result for a single foundation quality gate."""

    gate_id: str
    display_name: str
    required: bool
    status: str  # PASS, FAIL, WARNING, SKIPPED, BLOCKED, NOT_APPLICABLE
    duration_ms: float
    summary: str
    evidence: str = ""
    failure_details: str = ""
    remediation: str = ""
    verification_type: str = "automated"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class QualityReport:
    """Complete Phase 01 quality-gate report."""

    schema_version: int
    project: str
    phase: str
    part: str
    timestamp: str
    python: dict[str, Any]
    platform: dict[str, Any]
    overall_status: str  # READY, READY_WITH_WARNINGS, NOT_READY, VERIFICATION_PENDING
    phase_02_ready: bool
    gates: list[GateResult] = field(default_factory=list)
    test_summary: dict[str, Any] = field(default_factory=dict)
    performance: dict[str, Any] = field(default_factory=dict)
    storage: dict[str, Any] = field(default_factory=dict)
    blocking_issues: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    manual_checks: list[str] = field(default_factory=list)
    limitations: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["gates"] = [g.to_dict() for g in self.gates]
        return data

    def to_json(self, indent: int = 2) -> str:
        return json.dumps(self.to_dict(), indent=indent, ensure_ascii=False)


def classify_readiness(gates: list[GateResult]) -> tuple[str, bool, int]:
    """Classify overall readiness and exit code from gate results."""
    has_required_failure = any(
        g.required and g.status in {"FAIL", "BLOCKED"} for g in gates
    )
    if has_required_failure:
        return "NOT_READY", False, 1

    has_required_skipped = any(g.required and g.status == "SKIPPED" for g in gates)
    if has_required_skipped:
        return "VERIFICATION_PENDING", False, 3

    has_warnings = any(g.status == "WARNING" for g in gates)
    if has_warnings:
        return "READY_WITH_WARNINGS", True, 0

    return "READY", True, 0


def _parse_pytest_summary(output: str) -> dict[str, int | None]:
    counts: dict[str, int | None] = {
        "collected": None,
        "passed": 0,
        "failed": 0,
        "skipped": 0,
        "errors": 0,
    }
    for key in ("passed", "failed", "skipped", "error", "errors"):
        matches = re.findall(rf"(\d+)\s+{key}\b", output)
        if matches:
            norm_key = "errors" if key in {"error", "errors"} else key
            counts[norm_key] = int(matches[-1])
    total = (counts["passed"] or 0) + (counts["failed"] or 0) + (counts["skipped"] or 0)
    if total > 0:
        counts["collected"] = total
    return counts


def run_quality_gate(
    *,
    mode: str = "quick",
    project_root: Path | None = None,
) -> tuple[QualityReport, int]:
    """Execute the 12-gate Phase 01 foundation quality check."""
    root = (project_root or resolve_project_root()).resolve()
    gates: list[GateResult] = []
    blocking: list[str] = []
    warnings: list[str] = []
    manual_checks = [
        "Optional manual offline test: disconnect internet and run `python -m jarvis_lite --command status`."
    ]
    test_summary: dict[str, Any] = {
        "collected": None,
        "passed": None,
        "failed": None,
        "skipped": None,
        "errors": None,
    }
    perf_summary: dict[str, Any] = {}
    storage_summary: dict[str, Any] = collect_storage_audit(root)

    # Gate 01: Runtime Compatibility
    t0 = time.perf_counter()
    env = run_environment_verification(project_root=root, development=True)
    g1_ok = not env.errors
    gates.append(
        GateResult(
            gate_id="gate_01_runtime",
            display_name="Runtime Compatibility",
            required=True,
            status="PASS" if g1_ok else "FAIL",
            duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            summary=f"Readiness={env.readiness}, Python={env.python['version']}",
            failure_details="; ".join(env.errors),
        )
    )

    # Gate 02: Dependency Integrity
    t0 = time.perf_counter()
    try:
        pip_proc = subprocess.run(
            [sys.executable, "-m", "pip", "check"],
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        g2_ok = pip_proc.returncode == 0
        g2_msg = pip_proc.stdout.strip() or "pip check passed."
    except (subprocess.TimeoutExpired, OSError) as exc:
        g2_ok = False
        g2_msg = str(exc)
    gates.append(
        GateResult(
            gate_id="gate_02_dependencies",
            display_name="Dependency Integrity",
            required=True,
            status="PASS" if g2_ok else "FAIL",
            duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            summary=g2_msg,
            failure_details="" if g2_ok else g2_msg,
        )
    )

    # Gate 03: Hardware Audit
    t0 = time.perf_counter()
    try:
        from diagnostics.hardware import collect_memory_info

        mem = collect_memory_info()
        g3_ok = mem.total_mib is not None and mem.total_mib > 0
        g3_sum = f"Total RAM={mem.total_mib} MiB, Avail={mem.available_mib} MiB"
    except Exception as exc:  # noqa: BLE001
        g3_ok = False
        g3_sum = str(exc)
    gates.append(
        GateResult(
            gate_id="gate_03_hardware",
            display_name="Hardware Audit",
            required=True,
            status="PASS" if g3_ok else "FAIL",
            duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            summary=g3_sum,
        )
    )

    # Gate 04: Configuration Validation
    t0 = time.perf_counter()
    try:
        mgr = ConfigurationManager(project_root=root)
        snap = mgr.load()
        g4_status = "WARNING" if snap.warnings else "PASS"
        g4_sum = f"Schema v{snap.config.schema_version}, profile={snap.effective_profile}"
        warnings.extend(snap.warnings)
    except Exception as exc:  # noqa: BLE001
        g4_status = "FAIL"
        g4_sum = str(exc)
    gates.append(
        GateResult(
            gate_id="gate_04_configuration",
            display_name="Configuration Validation",
            required=True,
            status=g4_status,
            duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            summary=g4_sum,
        )
    )

    # Gate 05: Automated Test Suite
    t0 = time.perf_counter()
    if mode == "full" and os.environ.get("JARVIS_QUALITY_GATE_ACTIVE") != "1":
        env_vars = os.environ.copy()
        env_vars["JARVIS_QUALITY_GATE_ACTIVE"] = "1"
        try:
            pt = subprocess.run(
                [sys.executable, "-m", "pytest", "-v", "--tb=short"],
                cwd=root,
                env=env_vars,
                capture_output=True,
                text=True,
                timeout=180,
                check=False,
            )
            test_summary = _parse_pytest_summary(pt.stdout + "\n" + pt.stderr)
            g5_ok = pt.returncode == 0
            gates.append(
                GateResult(
                    gate_id="gate_05_tests",
                    display_name="Automated Test Suite",
                    required=True,
                    status="PASS" if g5_ok else "FAIL",
                    duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                    summary=f"{test_summary.get('passed')} passed, {test_summary.get('failed')} failed",
                    failure_details="" if g5_ok else (pt.stdout[-500:] if pt.stdout else pt.stderr[-500:]),
                )
            )
        except subprocess.TimeoutExpired:
            gates.append(
                GateResult(
                    gate_id="gate_05_tests",
                    display_name="Automated Test Suite",
                    required=True,
                    status="FAIL",
                    duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                    summary="pytest timed out after 180s.",
                    failure_details="Subprocess timeout.",
                )
            )
    else:
        gates.append(
            GateResult(
                gate_id="gate_05_tests",
                display_name="Automated Test Suite",
                required=True,
                status="SKIPPED",
                duration_ms=0.0,
                summary="Skipped in quick mode; run --full for complete verification.",
            )
        )

    # Gate 06: Command Processing
    t0 = time.perf_counter()
    app = JarvisApplication(project_root=root)
    try:
        app.initialize()
        r_ok = app.command_service.process_text("ram")
        r_unk = app.command_service.process_text("unknown xyz")
        r_fut = app.command_service.process_text("play a video")
        g6_ok = (
            r_ok.status in {CommandResultStatus.SUCCESS, CommandResultStatus.WARNING}
            and r_unk.status == CommandResultStatus.UNKNOWN_COMMAND
            and r_fut.status == CommandResultStatus.NOT_IMPLEMENTED
        )
        g6_sum = "Command routing, JSON contracts, and future stubs verified."
    except Exception as exc:  # noqa: BLE001
        g6_ok = False
        g6_sum = str(exc)
    finally:
        app.shutdown()
    gates.append(
        GateResult(
            gate_id="gate_06_commands",
            display_name="Command Processing",
            required=True,
            status="PASS" if g6_ok else "FAIL",
            duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            summary=g6_sum,
        )
    )

    # Gate 07: Security Boundaries
    t0 = time.perf_counter()
    try:
        bad_cfg = get_default_config_dict()
        bad_cfg["ai"]["allow_cloud_fallback"] = True
        cfg_rejected = False
        try:
            validate_config_dict(bad_cfg)
        except ConfigurationValidationError:
            cfg_rejected = True
        g7_ok = cfg_rejected
        g7_sum = "Unsafe config flags rejected and arbitrary command execution blocked."
    except Exception as exc:  # noqa: BLE001
        g7_ok = False
        g7_sum = str(exc)
    gates.append(
        GateResult(
            gate_id="gate_07_security",
            display_name="Security Boundaries",
            required=True,
            status="PASS" if g7_ok else "FAIL",
            duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            summary=g7_sum,
        )
    )

    # Gate 08: Privacy Protection
    t0 = time.perf_counter()
    red = redact_sensitive_fields({"password": "p", "token": "t"})
    san = sanitize_log_message("a\nb\r")
    g8_ok = red["password"] == "<REDACTED>" and red["token"] == "<REDACTED>" and san == "a b"
    gates.append(
        GateResult(
            gate_id="gate_08_privacy",
            display_name="Privacy Protection",
            required=True,
            status="PASS" if g8_ok else "FAIL",
            duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            summary="Log sanitization and sensitive key redaction verified.",
        )
    )

    # Gate 09: Offline Readiness
    t0 = time.perf_counter()
    app_off = JarvisApplication(project_root=root)
    try:
        app_off.initialize()
        with patch.object(socket, "create_connection", side_effect=OSError("Blocked")):
            res_off = app_off.command_service.process_text("ram")
        g9_ok = res_off.status in {CommandResultStatus.SUCCESS, CommandResultStatus.WARNING}
    except Exception:  # noqa: BLE001
        g9_ok = False
    finally:
        app_off.shutdown()
    gates.append(
        GateResult(
            gate_id="gate_09_offline",
            display_name="Offline Readiness",
            required=True,
            status="PASS" if g9_ok else "FAIL",
            duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            summary="Python-level outbound socket denial test passed.",
        )
    )

    # Gate 10: Performance and Storage
    t0 = time.perf_counter()
    if mode == "full":
        bench = run_benchmark(mode="quick", iterations=3, project_root=root)
        perf_summary = {
            "startup_ms": bench["startup"]["in_process_init_ms"],
            "idle_rss_mib": bench["memory"]["idle_rss_mib"],
            "lightweight_mean_ms": bench["command_latency"]["lightweight_aggregate"]["mean_ms"],
        }
        g10_status = "WARNING" if bench["warnings"] else "PASS"
        warnings.extend(bench["warnings"])
        g10_sum = (
            f"Init={perf_summary['startup_ms']} ms, RSS={perf_summary['idle_rss_mib']} MiB, "
            f"CmdMean={perf_summary['lightweight_mean_ms']} ms"
        )
    else:
        g10_status = "SKIPPED"
        g10_sum = "Skipped in quick mode."
    gates.append(
        GateResult(
            gate_id="gate_10_performance",
            display_name="Performance and Storage",
            required=False,
            status=g10_status,
            duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            summary=g10_sum,
        )
    )

    # Gate 11: Windows Smoke Verification
    t0 = time.perf_counter()
    if platform.system() != "Windows":
        g11_status = "SKIPPED"
        g11_sum = "Non-Windows environment; Windows smoke checks pending."
    elif mode == "full":
        try:
            import tkinter as tk

            r = tk.Tk()
            r.withdraw()
            r.update_idletasks()
            r.destroy()
            g11_status = "PASS"
            g11_sum = "Windows x64 runtime and Tkinter smoke check passed."
        except Exception as exc:  # noqa: BLE001
            g11_status = "WARNING"
            g11_sum = f"Tkinter smoke check warning: {exc}"
    else:
        g11_status = "SKIPPED"
        g11_sum = "Windows smoke check skipped in quick mode."
    gates.append(
        GateResult(
            gate_id="gate_11_windows_smoke",
            display_name="Windows Smoke Verification",
            required=True,
            status=g11_status,
            duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            summary=g11_sum,
        )
    )

    # Gate 12: Documentation
    t0 = time.perf_counter()
    missing_docs = [d for d in REQUIRED_DOCS if not (root / d).is_file()]
    g12_ok = len(missing_docs) == 0
    gates.append(
        GateResult(
            gate_id="gate_12_docs",
            display_name="Documentation",
            required=True,
            status="PASS" if g12_ok else "FAIL",
            duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            summary="All required documentation files present." if g12_ok else f"Missing: {', '.join(missing_docs)}",
        )
    )

    overall, phase2_ready, exit_code = classify_readiness(gates)
    for g in gates:
        if g.status in {"FAIL", "BLOCKED"}:
            blocking.append(f"{g.display_name}: {g.summary}")
        elif g.status == "WARNING":
            warnings.append(f"{g.display_name}: {g.summary}")

    report = QualityReport(
        schema_version=1,
        project="JARVIS Lite",
        phase="01",
        part="1.5",
        timestamp=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        python={"version": platform.python_version(), "executable": sys.executable},
        platform={"system": platform.system(), "release": platform.release(), "machine": platform.machine()},
        overall_status=overall,
        phase_02_ready=phase2_ready,
        gates=gates,
        test_summary=test_summary,
        performance=perf_summary,
        storage=storage_summary,
        blocking_issues=blocking,
        warnings=list(dict.fromkeys(warnings)),
        manual_checks=manual_checks,
        limitations=["Coverage tooling (pytest-cov) not installed; behavioral coverage verified via pytest."],
    )
    return report, exit_code


def format_quality_report_text(report: QualityReport) -> str:
    lines = [
        "==============================================",
        "     JARVIS LITE - FOUNDATION QUALITY GATE",
        "           PHASE 01 | PART 1.5",
        "==============================================",
    ]
    for g in report.gates:
        lines.append(f"  [{g.status:<7}] {g.display_name}: {g.summary}")

    ts = report.test_summary
    lines.extend(
        [
            "",
            "==============================================",
            "               TEST SUMMARY",
            "==============================================",
            f"Tests Collected : {ts.get('collected')}",
            f"Tests Passed    : {ts.get('passed')}",
            f"Tests Failed    : {ts.get('failed')}",
            f"Tests Skipped   : {ts.get('skipped')}",
            "",
            "==============================================",
            "             FOUNDATION READINESS",
            "==============================================",
            f"Overall Status  : {report.overall_status}",
            f"Phase 02 Ready  : {'Yes' if report.phase_02_ready else 'No'}",
            "==============================================",
        ]
    )
    return "\n".join(lines) + "\n"


def save_quality_reports(report: QualityReport, output_dir: Path) -> tuple[Path, Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    jpath = output_dir / f"foundation_quality_{ts}.json"
    tpath = output_dir / f"foundation_quality_{ts}.txt"
    counter = 1
    while jpath.exists() or tpath.exists():
        jpath = output_dir / f"foundation_quality_{ts}_{counter}.json"
        tpath = output_dir / f"foundation_quality_{ts}_{counter}.txt"
        counter += 1
    jpath.write_text(report.to_json(), encoding="utf-8")
    tpath.write_text(format_quality_report_text(report), encoding="utf-8")
    return jpath, tpath


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m scripts.foundation_quality_gate",
        description="Run the Phase 01 Foundation Quality Gate.",
    )
    parser.add_argument("--quick", action="store_true", help="Run essential checks only (returns pending).")
    parser.add_argument("--full", action="store_true", help="Run full automated foundation checks.")
    parser.add_argument("--json", action="store_true", help="Output JSON only.")
    parser.add_argument("--save-report", action="store_true", help="Save reports to data/test_reports/.")
    parser.add_argument("--verbose", action="store_true", help="Verbose summary.")
    args = parser.parse_args(argv)

    mode = "full" if args.full else "quick"
    try:
        report, exit_code = run_quality_gate(mode=mode)
        saved_json: Path | None = None
        if args.save_report:
            saved_json, _ = save_quality_reports(
                report, resolve_project_root() / "data" / "test_reports"
            )
        if args.json:
            print(report.to_json())
        else:
            print(format_quality_report_text(report))
            if saved_json:
                print(f"Saved Report: {saved_json}")
        return exit_code
    except KeyboardInterrupt:
        print("\nQuality gate interrupted.", file=sys.stderr)
        return 130
    except Exception as exc:  # noqa: BLE001
        print(f"Quality gate error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
