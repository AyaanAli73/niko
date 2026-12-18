"""Unit tests verifying Phase 03 quality gate schema, status rules, and non-recursiveness."""

from __future__ import annotations

from pathlib import Path

import pytest

from scripts.browser_quality_gate import run_browser_quality_gate


@pytest.mark.unit
def test_browser_quality_gate_quick_mode_schema_and_truthful_readiness() -> None:
    root = Path(__file__).resolve().parents[2]
    rep = run_browser_quality_gate(mode="quick", project_root=root, save_report=False)
    assert rep["schema_version"] == 1
    assert rep["phase"] == "03"
    assert rep["part"] == "3.5"
    assert rep["dependency_status"]["new_dependencies_added"] == 0
    assert rep["overall_status"] in {"READY", "READY_WITH_WARNINGS", "VERIFICATION_PENDING"}
    assert len(rep["gate_results"]) == 25
    assert rep["automated_test_summary"]["executed"] is False
