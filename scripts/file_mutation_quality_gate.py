"""Phase 04 Part 4.2 Quality Gate verifier covering security, mutation contracts, checkpoints, and docs."""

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
from jarvis_lite.tools.registry import ToolRegistry  # noqa: E402

REQUIRED_PART42_DOCS = (
    "docs/file_mutation_reference.md",
    "docs/file_mutation_architecture.md",
    "docs/filesystem_security.md",
    "docs/phase_04/part_4_2_create_and_rename.md",
)

REQUIRED_PART42_TOOLS = (
    "files.create_folder",
    "files.create_file",
    "files.rename_file",
    "files.rename_folder",
    "files.inspect_mutation",
    "files.last_mutation",
    "files.mutation_capabilities",
)


@dataclass(frozen=True)
class GateCheck:
    name: str
    passed: bool
    detail: str


def run_quality_gate(*, run_pytest: bool = True) -> dict[str, Any]:
    checks: list[GateCheck] = []

    py_ok = sys.version_info[:2] == (3, 14)
    checks.append(GateCheck("python_3_14_runtime", py_ok, f"Python {platform.python_version()}"))

    mgr = ConfigurationManager(project_root=PROJECT_ROOT)
    snap = mgr.load()
    fl = snap.config.files
    sec_ok = (
        fl.mutations.allow_overwrite is False
        and fl.mutations.allow_recursive_parent_creation is False
        and fl.mutations.allow_cross_directory_move is False
        and fl.mutations.max_mutation_retries == 0
        and fl.mutations.require_rename_confirmation is True
    )
    checks.append(GateCheck("config_mutation_security_invariants", sec_ok, f"schema v{snap.config.schema_version}"))

    reg = register_builtin_tools(ToolRegistry(), finalize=True)
    missing_tools = [t for t in REQUIRED_PART42_TOOLS if not reg.contains(t)]
    checks.append(
        GateCheck(
            "canonical_mutation_tools_registered",
            not missing_tools,
            f"total_tools={len(reg.list_tools())}, missing={missing_tools}",
        )
    )

    health = run_health_check()
    comp_map = {c.identifier: c for c in health.components}
    fm_comp = comp_map.get("file_mutations")
    checks.append(
        GateCheck(
            "health_file_mutations_reported",
            fm_comp is not None and fm_comp.implemented,
            fm_comp.message if fm_comp else "missing",
        )
    )

    missing_docs = [d for d in REQUIRED_PART42_DOCS if not (PROJECT_ROOT / d).is_file()]
    checks.append(
        GateCheck(
            "part42_documentation_present",
            not missing_docs,
            "all required docs present" if not missing_docs else f"missing={missing_docs}",
        )
    )

    smoke_proc = subprocess.run(
        [sys.executable, "-m", "scripts.file_mutation_smoke_test", "--json"],
        cwd=str(PROJECT_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    smoke_ok = smoke_proc.returncode == 0
    checks.append(
        GateCheck(
            "synthetic_windows_mutation_smoke",
            smoke_ok,
            "PASS" if smoke_ok else f"exit={smoke_proc.returncode}: {smoke_proc.stdout}",
        )
    )

    if run_pytest:
        test_files = [
            "tests/test_filename_validation.py",
            "tests/test_file_write_permissions.py",
            "tests/test_file_mutation_preflight.py",
            "tests/test_folder_creation.py",
            "tests/test_file_creation.py",
            "tests/test_file_rename.py",
            "tests/test_folder_rename.py",
            "tests/test_file_collisions.py",
            "tests/test_file_mutation_verification.py",
            "tests/test_file_mutation_security.py",
            "tests/test_file_mutation_integration.py",
            "tests/smoke/test_windows_file_mutation_smoke.py",
        ]
        tp = subprocess.run(
            [sys.executable, "-m", "pytest", *test_files, "-q"],
            cwd=str(PROJECT_ROOT),
            capture_output=True,
            text=True,
            check=False,
        )
        checks.append(
            GateCheck(
                "part42_automated_tests",
                tp.returncode == 0,
                tp.stdout.strip().splitlines()[-1] if tp.stdout.strip() else f"exit={tp.returncode}",
            )
        )

    passed_all = all(c.passed for c in checks)
    return {
        "gate": "PHASE_04_PART_4_2_CREATE_AND_RENAME",
        "overall_status": "READY" if passed_all else "BLOCKED",
        "passed_count": sum(1 for c in checks if c.passed),
        "total_checks": len(checks),
        "checks": [asdict(c) for c in checks],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run JARVIS Lite Phase 04 Part 4.2 Quality Gate.")
    parser.add_argument("--quick", action="store_true", help="Skip full pytest execution inside gate.")
    parser.add_argument("--json", action="store_true", help="Emit JSON output.")
    args = parser.parse_args(argv)

    rep = run_quality_gate(run_pytest=not args.quick)
    if args.json:
        print(json.dumps(rep, indent=2))
    else:
        print(f"Part 4.2 Quality Gate: {rep['overall_status']} ({rep['passed_count']}/{rep['total_checks']})")
        for c in rep["checks"]:
            print(f"  - {c['name']:<38} [{'PASS' if c['passed'] else 'FAIL'}] {c['detail']}")
    return 0 if rep["overall_status"] == "READY" else 1


if __name__ == "__main__":
    raise SystemExit(main())
