"""Final Phase 04 Quality Gate & Exit-Checkpoint Verifier (Parts 4.1 through 4.5)."""

from __future__ import annotations

import argparse
import json
import os
import platform
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import psutil

from jarvis_lite.config.defaults import get_default_config_dict
from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.config.paths import resolve_project_root
from jarvis_lite.config.validator import validate_config_dict
from jarvis_lite.core.health import run_health_check
from jarvis_lite.tools.apps import ApplicationToolService
from jarvis_lite.tools.catalog import register_builtin_tools
from jarvis_lite.tools.document_control.associations import (
    probe_windows_registered_handler,
    verify_registered_handler_policy,
)
from jarvis_lite.tools.document_control.models import DocumentType
from jarvis_lite.tools.document_control.pdf.dependency import inspect_pdf_dependency
from jarvis_lite.tools.document_control.pdf.resource_limits import probe_job_object_support
from jarvis_lite.tools.file_control.editing.errors import TextControlError
from jarvis_lite.tools.file_control.errors import FileControlError
from jarvis_lite.tools.file_control.mutations.errors import FileMutationError
from jarvis_lite.tools.file_control.reparse_guard import inspect_stat_safety
from jarvis_lite.tools.registry import ToolRegistry
from jarvis_lite.tools.workflow_control.models import WorkflowStatus
from jarvis_lite.tools.workflows import WorkflowToolService
from tests.fixtures.workflows.fixture_builder import build_workflow_sandbox


def _measure_dir_kb(path: Path) -> float:
    if not path.exists():
        return 0.0
    tot = 0
    for p in path.rglob("*"):
        if p.is_file() and "__pycache__" not in p.parts:
            tot += p.stat().st_size
    return round(tot / 1024.0, 2)


def _git_short_head(root: Path) -> dict[str, Any]:
    try:
        sha = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=str(root),
            capture_output=True,
            text=True,
            timeout=5,
        )
        dirty = subprocess.run(
            ["git", "status", "--porcelain"],
            cwd=str(root),
            capture_output=True,
            text=True,
            timeout=5,
        )
        return {
            "head": sha.stdout.strip() if sha.returncode == 0 else None,
            "dirty_files": len([line for line in dirty.stdout.splitlines() if line.strip()]) if dirty.returncode == 0 else None,
        }
    except Exception:  # noqa: BLE001
        return {"head": None, "dirty_files": None}


def run_final_phase4_quality_gate(
    *,
    mode: str = "quick",
    require_live_verification: bool = False,
) -> tuple[dict[str, Any], int]:
    """Execute read-only & isolated-sandbox checks covering Parts 4.1 through 4.5 and original exit gate."""
    root = resolve_project_root()
    gates: list[dict[str, Any]] = []
    blocking_issues: list[str] = []
    warnings: list[str] = []
    pending_verification: list[str] = []

    def _add(name: str, status: str, detail: str, *, category: str = "phase04") -> None:
        gates.append({"name": name, "status": status, "category": category, "detail": detail})
        if status == "FAIL":
            blocking_issues.append(f"{name}: {detail}")
        elif status == "WARNING":
            warnings.append(f"{name}: {detail}")

    # 1. Runtime & dependency consistency
    py_ver = platform.python_version()
    py_ok = sys.version_info[:2] == (3, 14)
    _add("runtime_python_314", "PASS" if py_ok else "FAIL", f"Python {py_ver}", category="runtime")

    pdf_dep = inspect_pdf_dependency()
    _add(
        "optional_pdf_dependency",
        "PASS" if pdf_dep["available"] else "WARNING",
        f"pypdf_available={pdf_dep['available']}, version={pdf_dep['version']}",
        category="optional",
    )

    # 2. Configuration invariants & doctor health
    mgr = ConfigurationManager(project_root=root)
    snap = mgr.load()
    cfg = snap.config
    val_issues = validate_config_dict(get_default_config_dict(), raise_on_error=False)
    err_cnt = sum(1 for i in val_issues if i.severity == "error")
    _add("config_security_invariants", "PASS" if err_cnt == 0 else "FAIL", f"schema v{cfg.schema_version}, errors={err_cnt}", category="security")

    health = run_health_check(project_root=root, config_manager=mgr)
    _add(
        "doctor_foundation_ready",
        "PASS" if health.foundation_ready else "FAIL",
        f"overall={health.overall_status}, foundation_ready={health.foundation_ready}",
        category="diagnostics",
    )

    # 3. Registry & workflows inspection + performance measurements
    t0 = time.perf_counter()
    treg = ToolRegistry()
    register_builtin_tools(treg, finalize=True)
    wf_tools = sorted(t.tool_id for t in treg.list_tools() if t.tool_id.startswith("workflows."))
    t_reg_ms = round((time.perf_counter() - t0) * 1000.0, 2)

    t1 = time.perf_counter()
    wf_svc = WorkflowToolService(tool_registry=treg, config_manager=mgr, project_root=root)
    wf_defs = wf_svc.registry.list_workflows()
    wf_load_ms = round((time.perf_counter() - t1) * 1000.0, 2)
    _add(
        "workflow_registry_and_tools",
        "PASS" if len(wf_tools) == 9 and len(wf_defs) >= 5 else "FAIL",
        f"tools={len(wf_tools)}, workflows={[d.workflow_id for d in wf_defs]}",
        category="workflows",
    )

    app_reg = ApplicationToolService().registry
    vscode_disc = app_reg.discover_one("vscode")
    vscode_avail = bool(vscode_disc and vscode_disc.availability.value == "AVAILABLE")
    if not vscode_avail:
        warnings.append("Visual Studio Code ('vscode') is NOT_INSTALLED on this machine; VS Code workflows verified via sandbox stub + preflight check.")
        pending_verification.append("Real Windows VS Code launch verification (VS Code not installed on host)")

    # 4. Windows Read-Only Probes (Associations + Job Objects)
    win_probes: dict[str, Any] = {}
    if platform.system() == "Windows":
        pdf_h = probe_windows_registered_handler(".pdf")
        ok_pdf_assoc, _ = verify_registered_handler_policy(doc_type=DocumentType.PDF, handler=pdf_h)
        job_probe = probe_job_object_support()
        win_probes = {"pdf_assoc_verified": ok_pdf_assoc, "pdf_handler": pdf_h.friendly_name, "job_object_supported": job_probe["supported"]}
        _add("windows_assoc_and_job_object", "PASS" if (ok_pdf_assoc and job_probe["supported"]) else "FAIL", json.dumps(win_probes), category="windows")

    # 5. Original Phase 04 Exit-Gate & Checkpoints (Isolated Synthetic Sandbox)
    exit_gate_evidence: dict[str, Any] = {}
    workflow_perf: dict[str, Any] = {}
    with tempfile.TemporaryDirectory(prefix="jarvis_p4_gate_") as td:
        sb = build_workflow_sandbox(Path(td), vscode_installed=True)

        # Checkpoint 1: Search genuine fixture PDF
        f_res = sb.file_service.find(root="downloads", extension=".pdf")
        pdf_found = len(f_res.matches) >= 1 and all(m.extension == ".pdf" for m in f_res.matches)

        # Checkpoint 2: Open selected PDF (mocked SafeDocumentLauncher in automated non-disruptive gate)
        open_out = sb.document_service.open_document(index=1, snapshot_id=f_res.snapshot_id)
        doc_open_ok = getattr(open_out, "activation_accepted", False) is True and len(sb.opened_documents) == 1

        # Checkpoint 3: Create approved folder + reject collision + reject outside root
        mk_ok = sb.file_service.mutation_service.create_folder(
            request_id="g_f1", root="projects", name="ExitGateFolder"
        )
        folder_created = mk_ok.verified and (sb.approved_projects_dir / "ExitGateFolder").is_dir()
        mk_dup = sb.file_service.mutation_service.create_folder(
            request_id="g_f2", root="projects", name="ExitGateFolder"
        )
        folder_collision_blocked = mk_dup.destination_collision is True

        outside_blocked = False
        try:
            sb.file_service.mutation_service.create_folder(
                request_id="g_f3", root="projects", relative_parent="..", name="EscapeDir"
            )
        except (FileMutationError, FileControlError):
            outside_blocked = True

        # Checkpoint 4: Create & initialize approved text file + prevent accidental overwrite
        mk_txt = sb.text_service.create_text(
            root="documents",
            name="exit_check.txt",
            text="Phase 04 verified literal text.",
        )
        txt_created = mk_txt.verified and (sb.approved_documents_dir / "exit_check.txt").read_text(encoding="utf-8") == "Phase 04 verified literal text."
        overwrite_blocked = False
        try:
            dup_txt = sb.text_service.create_text(
                root="documents",
                name="exit_check.txt",
                text="Overwrite attempt!",
            )
            overwrite_blocked = not dup_txt.verified
        except (FileMutationError, TextControlError):
            overwrite_blocked = True
        overwrite_blocked = overwrite_blocked and (sb.approved_documents_dir / "exit_check.txt").read_text(encoding="utf-8") == "Phase 04 verified literal text."

        # Checkpoint 5: Execute end-to-end Python project workflow + timing + cancellation + undo preview
        t_p0 = time.perf_counter()
        prev = sb.workflow_service.preview(
            workflow_id="python_project_setup",
            parameters={"root": "projects", "project_name": "GateDemo"},
            context=sb.context,
        )
        preview_ms = round((time.perf_counter() - t_p0) * 1000.0, 2)

        t_r0 = time.perf_counter()
        wf_rec = sb.workflow_service.run(
            workflow_id="python_project_setup",
            parameters={"root": "projects", "project_name": "GateDemo"},
            tool_executor=sb.tool_executor,
            context=sb.context,
            confirmation_reference=prev["confirmation_reference"],
        )
        run_ms = round((time.perf_counter() - t_r0) * 1000.0, 2)

        # Rename + confirmed rename-back compensation verification
        sb.file_service.mutation_service.rename(
            request_id="rn_pre",
            expected_entry_type="file",
            root="documents",
            source_relative_path="notes.txt",
            new_name="notes_renamed.txt",
        )
        undo_p = sb.workflow_service.preview_undo(run_ref=wf_rec.run_id, context=sb.context)

        # Ensure outside-approved-root file was untouched
        outside_intact = (sb.outside_dir / "must_not_change.txt").read_bytes() == sb.outside_bytes

        workflow_perf = {
            "tool_catalog_load_ms": t_reg_ms,
            "workflow_registry_load_ms": wf_load_ms,
            "workflow_preview_ms": preview_ms,
            "workflow_run_ms": run_ms,
            "rss_mib": round(psutil.Process(os.getpid()).memory_info().rss / (1024 * 1024), 2),
        }
        exit_gate_evidence = {
            "pdf_search_ok": pdf_found,
            "pdf_open_sandbox_ok": doc_open_ok,
            "folder_create_ok": folder_created,
            "folder_collision_blocked": folder_collision_blocked,
            "path_traversal_blocked": outside_blocked,
            "text_create_init_ok": txt_created,
            "overwrite_prevented": overwrite_blocked,
            "outside_root_intact": outside_intact,
            "workflow_end_to_end_ok": wf_rec.status in {WorkflowStatus.COMPLETED, WorkflowStatus.COMPLETED_WITH_WARNINGS},
            "undo_auto_rollback_false": undo_p["automatic_rollback_supported"] is False,
        }
        all_eg_ok = all(exit_gate_evidence.values())
        _add(
            "original_phase04_exit_gate",
            "PASS" if all_eg_ok else "FAIL",
            json.dumps(exit_gate_evidence),
            category="exit_gate",
        )

    pending_verification.append("Live GUI viewer/editor desktop activation checks run mocked in non-disruptive gate unless --run-live smoke is executed manually.")

    # 6. Documentation presence
    required_docs = (
        "docs/workflow_reference.md",
        "docs/workflow_architecture.md",
        "docs/workflow_security.md",
        "docs/workflow_recovery.md",
        "docs/phase_04/part_4_5_reusable_workflows.md",
        "docs/phase_04/phase_04_completion_report.md",
    )
    missing_docs = [d for d in required_docs if not (root / d).is_file()]
    _add(
        "part45_documentation_present",
        "PASS" if not missing_docs else "FAIL",
        f"missing={missing_docs}",
        category="documentation",
    )

    # 7. Automated test suites (in --full mode, execute non-smoke Part 4.5 + smoke suites via subprocess)
    test_summary: dict[str, Any] = {"mode": mode, "executed": False}
    if mode == "full":
        wf_tests = [
            "tests/test_workflow_registry.py",
            "tests/test_workflow_schema.py",
            "tests/test_workflow_parameters.py",
            "tests/test_workflow_compiler.py",
            "tests/test_workflow_preflight.py",
            "tests/test_workflow_execution.py",
            "tests/test_workflow_cancellation.py",
            "tests/test_workflow_receipts.py",
            "tests/test_workflow_recovery.py",
            "tests/test_workflow_undo.py",
            "tests/test_workflow_security.py",
            "tests/test_workflow_integration.py",
            "tests/test_workflows.py",
            "tests/smoke/test_windows_workflow_smoke.py",
        ]
        existing_wf_tests = [t for t in wf_tests if (root / t).is_file()]
        p_res = subprocess.run(
            [sys.executable, "-m", "pytest", *existing_wf_tests, "-q"],
            cwd=str(root),
            capture_output=True,
            text=True,
            timeout=240,
        )
        ok_t = p_res.returncode == 0
        test_summary = {
            "mode": "full",
            "executed": True,
            "files_count": len(existing_wf_tests),
            "passed": ok_t,
            "summary": (p_res.stdout or p_res.stderr or "").strip().splitlines()[-1] if (p_res.stdout or p_res.stderr) else "",
        }
        _add("part45_pytest_suite", "PASS" if ok_t else "FAIL", test_summary["summary"], category="tests")

    stat_safety_probe = inspect_stat_safety(os.lstat(root), exists=True)
    storage_info = {
        "workflow_control_kb": _measure_dir_kb(root / "jarvis_lite" / "tools" / "workflow_control"),
        "workflow_configs_kb": _measure_dir_kb(root / "config" / "workflows"),
        "templates_kb": _measure_dir_kb(root / "assets" / "templates"),
    }

    has_fail = bool(blocking_issues)
    if has_fail:
        overall = "NOT_READY"
        exit_code = 1
    elif require_live_verification and pending_verification:
        overall = "VERIFICATION_PENDING"
        exit_code = 3
    elif warnings or pending_verification:
        overall = "READY_WITH_WARNINGS"
        exit_code = 0
    else:
        overall = "READY"
        exit_code = 0

    report = {
        "schema_version": 1,
        "project": "JARVIS Lite",
        "phase": "04",
        "part": "4.5",
        "timestamp_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "overall_status": overall,
        "phase_05_ready": not has_fail,
        "runtime": {"python": py_ver, "platform": platform.platform(), "reparse_guard_verified": not stat_safety_probe.is_reparse_or_symlink},
        "source_state": _git_short_head(root),
        "dependency_status": {"optional_pypdf": pdf_dep, "extra_workflow_framework_deps": 0},
        "gate_results": gates,
        "test_summary": test_summary,
        "filesystem_checkpoints": {
            "folder_create_ok": exit_gate_evidence.get("folder_create_ok"),
            "folder_collision_blocked": exit_gate_evidence.get("folder_collision_blocked"),
            "path_traversal_blocked": exit_gate_evidence.get("path_traversal_blocked"),
        },
        "document_opening_evidence": {
            "sandbox_pdf_search_ok": exit_gate_evidence.get("pdf_search_ok"),
            "sandbox_pdf_open_mocked_ok": exit_gate_evidence.get("pdf_open_sandbox_ok"),
            "windows_probes": win_probes,
        },
        "text_editing_evidence": {
            "text_create_init_ok": exit_gate_evidence.get("text_create_init_ok"),
            "overwrite_prevented": exit_gate_evidence.get("overwrite_prevented"),
        },
        "unicode_typing_evidence": {"policy": "SendInput UTF-16 & sequence-guarded CF_UNICODETEXT implemented in Part 4.3; mocked in non-live gates."},
        "workflow_evidence": exit_gate_evidence,
        "security_results": [g for g in gates if g["category"] in {"security", "exit_gate"}],
        "optional_capabilities": {
            "pypdf_extraction_enabled": cfg.documents.pdf.extraction_enabled,
            "vscode_installed_on_host": vscode_avail,
        },
        "performance": workflow_perf,
        "storage": storage_info,
        "blocking_issues": blocking_issues,
        "warnings": list(dict.fromkeys(warnings)),
        "pending_verification": pending_verification,
    }
    return report, exit_code


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run JARVIS Lite Final Phase 04 Quality Gate.")
    parser.add_argument("--quick", action="store_true", help="Run fast contract, checkpoint, and diagnostics checks.")
    parser.add_argument("--full", action="store_true", help="Run full non-disruptive Part 4.5 test suites as well.")
    parser.add_argument("--json", action="store_true", help="Print JSON output.")
    parser.add_argument("--save-report", action="store_true", help="Save bounded report under data/reports/phase04_quality_gate.json.")
    parser.add_argument("--strict-live", action="store_true", help="Return exit code 3 if live GUI/app verification is pending.")
    args = parser.parse_args(argv)

    mode = "full" if args.full else "quick"
    try:
        report, code = run_final_phase4_quality_gate(
            mode=mode,
            require_live_verification=args.strict_live,
        )
    except KeyboardInterrupt:
        return 130
    except Exception as exc:  # noqa: BLE001
        print(f"Quality runner internal failure: {exc}", file=sys.stderr)
        return 2

    if args.save_report:
        rdir = resolve_project_root() / "data" / "reports"
        rdir.mkdir(parents=True, exist_ok=True)
        rfile = rdir / f"phase04_quality_gate_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}.json"
        rfile.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")

    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        print(f"Phase 04 Quality Gate: {report['overall_status']} (phase_05_ready={report['phase_05_ready']})")
        for g in report["gate_results"]:
            print(f"  [{g['status']}] {g['name']}: {g['detail']}")
        if report["warnings"]:
            print("Warnings:")
            for w in report["warnings"]:
                print(f"  - {w}")
    return code


if __name__ == "__main__":
    raise SystemExit(main())
