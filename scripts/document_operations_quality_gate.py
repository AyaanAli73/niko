"""Phase 04 Part 4.4 Quality Gate verifying core document opening & optional PDF extraction separation."""

from __future__ import annotations

import argparse
import json
import platform
import subprocess
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from jarvis_lite.config.manager import ConfigurationManager  # noqa: E402
from jarvis_lite.core.health import run_health_check  # noqa: E402
from jarvis_lite.tools.catalog import register_builtin_tools  # noqa: E402
from jarvis_lite.tools.document_control.pdf.dependency import inspect_pdf_dependency  # noqa: E402
from jarvis_lite.tools.document_control.pdf.resource_limits import probe_job_object_support  # noqa: E402
from jarvis_lite.tools.registry import ToolRegistry  # noqa: E402

REQUIRED_PART44_DOCS = (
    "docs/document_operations_reference.md",
    "docs/pdf_extraction_architecture.md",
    "docs/document_security.md",
    "docs/phase_04/part_4_4_document_operations.md",
)

REQUIRED_PART44_TOOLS = (
    "documents.open",
    "documents.get_metadata",
    "documents.status",
    "documents.inspect_viewers",
    "documents.clear_context",
    "documents.pdf_metadata",
    "documents.pdf_page_count",
    "documents.pdf_extract_text",
    "documents.pdf_search",
)


@dataclass(frozen=True)
class GateCheck:
    name: str
    passed: bool
    detail: str
    category: str = "core"


def run_quality_gate(*, run_pytest: bool = True) -> dict[str, Any]:
    checks: list[GateCheck] = []

    py_ok = sys.version_info[:2] == (3, 14)
    checks.append(GateCheck("python_3_14_runtime", py_ok, f"Python {platform.python_version()}"))

    mgr = ConfigurationManager(project_root=PROJECT_ROOT)
    snap = mgr.load()
    fl = snap.config.files
    docs = snap.config.documents
    sec_ok = (
        docs.require_verified_handler is True
        and docs.require_approved_root is True
        and docs.allow_remote_documents is False
        and docs.allow_executable_opening is False
        and docs.allow_document_upload is False
        and docs.pdf.require_worker_resource_controls is True
        and docs.pdf.allow_encrypted_extraction is False
        and docs.pdf.allow_ocr is False
        and docs.pdf.allow_external_resources is False
        and docs.pdf.persist_extracted_text is False
        and docs.pdf.log_document_contents is False
        and all(
            (not r.approved) and (not r.allow_document_open) and (not r.allow_pdf_extract)
            for r in fl.roots.values()
        )
    )
    checks.append(GateCheck("config_document_security_invariants", sec_ok, f"schema v{snap.config.schema_version}"))

    reg = register_builtin_tools(ToolRegistry(), finalize=True)
    missing_tools = [t for t in REQUIRED_PART44_TOOLS if not reg.contains(t)]
    checks.append(
        GateCheck(
            "canonical_part44_tools_registered",
            not missing_tools,
            f"total_tools={len(reg.list_tools())}, missing={missing_tools}",
        )
    )

    health = run_health_check(project_root=PROJECT_ROOT, config_manager=mgr)
    comp_map = {c.identifier: c.status for c in health.components}
    health_ok = health.foundation_ready and comp_map.get("document_operations") in {"HEALTHY", "DISABLED"}
    checks.append(
        GateCheck(
            "health_doctor_document_operations",
            health_ok,
            f"document_operations={comp_map.get('document_operations')}, pdf_extraction={comp_map.get('pdf_extraction')}",
        )
    )

    from scripts.document_smoke_test import run_document_smoke

    smoke = run_document_smoke(run_live=False)
    checks.append(GateCheck("sandbox_document_checkpoint_smoke", smoke["status"] == "OK", json.dumps(smoke)))

    dep = inspect_pdf_dependency()
    job = probe_job_object_support()
    checks.append(
        GateCheck(
            "windows_worker_resource_controls",
            bool(job["supported"]),
            job["reason"],
            category="optional_pdf",
        )
    )
    # Optional PDF extraction check passes gracefully if extraction_enabled=False and pypdf absent; fails ONLY if extraction_enabled=True and pypdf missing
    pdf_opt_ok = bool(dep["available"] or (not docs.pdf.extraction_enabled))
    checks.append(
        GateCheck(
            "optional_pdf_dependency_consistency",
            pdf_opt_ok,
            f"extraction_enabled={docs.pdf.extraction_enabled}, pypdf_available={dep['available']}, version={dep['version']}",
            category="optional_pdf",
        )
    )

    missing_docs = [d for d in REQUIRED_PART44_DOCS if not (PROJECT_ROOT / d).is_file()]
    checks.append(GateCheck("part44_documentation_present", not missing_docs, f"missing={missing_docs}"))

    if run_pytest:
        part44_tests = [
            "tests/test_document_selection.py",
            "tests/test_document_associations.py",
            "tests/test_document_opening.py",
            "tests/test_document_metadata.py",
            "tests/test_pdf_metadata.py",
            "tests/test_pdf_page_ranges.py",
            "tests/test_pdf_extraction.py",
            "tests/test_pdf_search.py",
            "tests/test_pdf_worker.py",
            "tests/test_document_security.py",
            "tests/test_document_integration.py",
        ]
        existing = [p for p in part44_tests if (PROJECT_ROOT / p).is_file()]
        if len(existing) == len(part44_tests):
            proc = subprocess.run(
                [sys.executable, "-m", "pytest", *existing, "-q"],
                cwd=str(PROJECT_ROOT),
                capture_output=True,
                text=True,
                check=False,
            )
            checks.append(
                GateCheck(
                    "part44_pytest_suite",
                    proc.returncode == 0,
                    proc.stdout.strip().splitlines()[-1] if proc.stdout.strip() else proc.stderr.strip(),
                )
            )
        else:
            missing_t = [p for p in part44_tests if p not in existing]
            checks.append(GateCheck("part44_pytest_suite", False, f"missing test files: {missing_t}"))

    core_ok = all(c.passed for c in checks if c.category == "core")
    opt_pdf_ready = bool(dep["available"] and job["supported"] and docs.pdf.extraction_enabled)
    return {
        "gate": "PHASE_04_PART_4_4",
        "core_status": "READY" if core_ok else "NOT_READY",
        "optional_pdf_extraction_status": "READY" if opt_pdf_ready else "OPTIONAL_DEPENDENCY_NOT_INSTALLED",
        "phase_04_complete": False,  # Part 4.5 still pending
        "passed_checks": sum(1 for c in checks if c.passed),
        "total_checks": len(checks),
        "checks": [asdict(c) for c in checks],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Verify Phase 04 Part 4.4 document readiness.")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--skip-pytest", action="store_true")
    args = parser.parse_args(argv)
    rep = run_quality_gate(run_pytest=not args.skip_pytest)
    if args.json:
        print(json.dumps(rep, indent=2))
    else:
        print(
            f"JARVIS Lite Part 4.4 Gate: core={rep['core_status']}, "
            f"optional_pdf={rep['optional_pdf_extraction_status']} "
            f"({rep['passed_checks']}/{rep['total_checks']})"
        )
        for c in rep["checks"]:
            mark = "PASS" if c["passed"] else "FAIL"
            print(f"  [{mark}] ({c['category']}) {c['name']}: {c['detail']}")
    return 0 if rep["core_status"] == "READY" else 1


if __name__ == "__main__":
    raise SystemExit(main())
