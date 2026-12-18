"""Controlled Windows smoke test for Part 4.5 workflows & Phase 04 quick gate contracts."""

from __future__ import annotations

import pytest

from scripts.file_workflow_quality_gate import run_final_phase4_quality_gate
from scripts.workflow_smoke_test import run_workflow_smoke


@pytest.mark.smoke
def test_windows_workflow_and_phase04_gate_smoke() -> None:
    smoke = run_workflow_smoke(run_live=False)
    assert smoke["status"] == "OK"
    assert smoke["dry_run_no_mutation"] is True
    assert smoke["duplicate_collision_blocked"] == "DESTINATION_ALREADY_EXISTS"
    assert smoke["partial_completion_verified"] == "PARTIALLY_COMPLETED"
    assert smoke["cancellation_verified"] == "CANCELLED"

    rep, _ = run_final_phase4_quality_gate(mode="quick", require_live_verification=False)
    assert rep["workflow_evidence"]["pdf_search_ok"] is True
    assert rep["workflow_evidence"]["folder_create_ok"] is True
    assert rep["workflow_evidence"]["path_traversal_blocked"] is True
    assert rep["workflow_evidence"]["overwrite_prevented"] is True
