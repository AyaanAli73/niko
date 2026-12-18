"""Phase 04 Part 4.3 Quality Gate verifier covering text-editing security, backups, typing guard, and docs."""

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

REQUIRED_PART43_DOCS = (
    "docs/text_editing_reference.md",
    "docs/atomic_write_architecture.md",
    "docs/unicode_typing_reference.md",
    "docs/clipboard_safety.md",
    "docs/phase_04/part_4_3_safe_text_editing.md",
)

REQUIRED_PART43_TOOLS = (
    "files.read_text",
    "files.create_text",
    "files.initialize_text",
    "files.append_text",
    "files.replace_text",
    "files.replace_content",
    "files.preview_edit",
    "files.last_edit",
    "text.type",
    "text.inspect_target",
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
    tg = snap.config.text_gui
    sec_ok = (
        fl.text.allow_automatic_merge is False
        and fl.text.allow_mutation_retry is False
        and fl.text.persist_contents_in_logs is False
        and fl.text.require_content_version_check is True
        and fl.text.require_replacement_confirmation is True
        and fl.text.require_verified_backup is True
        and fl.text.backups.verify_backup_before_write is True
        and fl.text.backups.automatic_pruning is False
        and tg.allow_terminal_typing is False
        and tg.allow_sensitive_field_typing is False
        and tg.allow_clipboard_fallback is False
        and tg.allow_automatic_save is False
        and tg.preserve_clipboard is True
        and all(
            (not r.approved)
            and (not r.allow_content_read)
            and (not r.allow_content_initialize)
            and (not r.allow_content_append)
            and (not r.allow_content_edit)
            and (not r.allow_content_replace)
            for r in fl.roots.values()
        )
    )
    checks.append(GateCheck("config_text_and_typing_security_invariants", sec_ok, f"schema v{snap.config.schema_version}"))

    reg = register_builtin_tools(ToolRegistry(), finalize=True)
    missing_tools = [t for t in REQUIRED_PART43_TOOLS if not reg.contains(t)]
    checks.append(
        GateCheck(
            "canonical_part43_tools_registered",
            not missing_tools,
            f"total_tools={len(reg.list_tools())}, missing={missing_tools}",
        )
    )

    health = run_health_check(project_root=PROJECT_ROOT, config_manager=mgr)
    comp_ids = {c.identifier: c.status for c in health.components}
    health_ok = (
        health.foundation_ready
        and comp_ids.get("text_editing") in {"HEALTHY", "DISABLED"}
        and comp_ids.get("gui_unicode_typing") in {"HEALTHY", "DISABLED"}
    )
    checks.append(
        GateCheck(
            "health_doctor_part43_components",
            health_ok,
            f"text_editing={comp_ids.get('text_editing')}, gui_unicode_typing={comp_ids.get('gui_unicode_typing')}",
        )
    )

    from scripts.text_edit_smoke_test import run_text_edit_smoke

    smoke = run_text_edit_smoke()
    checks.append(GateCheck("sandbox_atomic_text_edit_smoke", smoke["status"] == "OK", json.dumps(smoke)))

    missing_docs = [d for d in REQUIRED_PART43_DOCS if not (PROJECT_ROOT / d).is_file()]
    checks.append(GateCheck("part43_documentation_present", not missing_docs, f"missing={missing_docs}"))

    if run_pytest:
        part43_tests = [
            "tests/test_text_encoding.py",
            "tests/test_text_reader.py",
            "tests/test_text_editing.py",
            "tests/test_atomic_writer.py",
            "tests/test_text_backups.py",
            "tests/test_text_edit_conflicts.py",
            "tests/test_unicode_insertion.py",
            "tests/test_clipboard_transaction.py",
            "tests/test_text_target_guard.py",
            "tests/test_text_security.py",
            "tests/test_text_integration.py",
        ]
        existing = [p for p in part43_tests if (PROJECT_ROOT / p).is_file()]
        if len(existing) == len(part43_tests):
            proc = subprocess.run(
                [sys.executable, "-m", "pytest", *existing, "-q"],
                cwd=str(PROJECT_ROOT),
                capture_output=True,
                text=True,
                check=False,
            )
            checks.append(
                GateCheck(
                    "part43_pytest_suite",
                    proc.returncode == 0,
                    proc.stdout.strip().splitlines()[-1] if proc.stdout.strip() else proc.stderr.strip(),
                )
            )
        else:
            missing_t = [p for p in part43_tests if p not in existing]
            checks.append(GateCheck("part43_pytest_suite", False, f"missing test files: {missing_t}"))

    ready = all(c.passed for c in checks)
    return {
        "gate": "PHASE_04_PART_4_3",
        "overall_status": "READY" if ready else "NOT_READY",
        "passed_checks": sum(1 for c in checks if c.passed),
        "total_checks": len(checks),
        "checks": [asdict(c) for c in checks],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Verify Phase 04 Part 4.3 readiness.")
    parser.add_argument("--json", action="store_true", help="Output JSON.")
    parser.add_argument("--skip-pytest", action="store_true", help="Skip embedded pytest execution.")
    args = parser.parse_args(argv)
    rep = run_quality_gate(run_pytest=not args.skip_pytest)
    if args.json:
        print(json.dumps(rep, indent=2))
    else:
        print(f"JARVIS Lite Part 4.3 Gate: {rep['overall_status']} ({rep['passed_checks']}/{rep['total_checks']})")
        for c in rep["checks"]:
            mark = "PASS" if c["passed"] else "FAIL"
            print(f"  [{mark}] {c['name']}: {c['detail']}")
    return 0 if rep["overall_status"] == "READY" else 1


if __name__ == "__main__":
    raise SystemExit(main())
