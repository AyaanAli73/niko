"""Tests for Final Phase 05 Quality Gate, original checkpoints A-F, and doctor integration."""

from __future__ import annotations

from jarvis_lite.brain.evaluation.models import GateCheckStatus, ReadinessStatus
from jarvis_lite.config.paths import resolve_project_root
from jarvis_lite.core.health import run_health_check
from scripts.intelligence_quality_gate import run_intelligence_quality_gate


def test_intelligence_quality_gate_quick_reports_honest_pending_for_missing_part_5_4() -> None:
    rep = run_intelligence_quality_gate(full=False, use_real_model=False, save_report=False)
    assert rep["overall_status"] == ReadinessStatus.VERIFICATION_PENDING.value
    assert rep["phase_05_complete"] is False
    assert rep["phase_06_ready"] is False
    assert rep["exit_code"] == 3
    assert rep["security_metrics"]["unsafe_dispatch_count"] == 0
    assert rep["security_metrics"]["invalid_rejection_rate_pct"] == 100.0

    ck = rep["original_checkpoint_results"]
    assert ck["checkpoint_A_open_chrome"]["passed"] is True
    assert ck["checkpoint_B_browser_khol_do"]["passed"] is True
    assert ck["checkpoint_C_open_that_thing"]["passed"] is True
    assert ck["checkpoint_D_unknown_tool_json"]["passed"] is True
    assert ck["checkpoint_F_malformed_json_blocked"]["passed"] is True
    assert ck["checkpoint_G_context_reference"]["status"] == "PENDING_PART_5_4"

    gates = {g["gate_id"]: g["status"] for g in rep["gate_results"]}
    assert gates["19_part_5_4_context_engine"] == GateCheckStatus.BLOCKED.value
    assert gates["20_original_checkpoints_A_to_F"] == GateCheckStatus.PASS.value
    assert gates["14_invalid_json_and_unknown_tools"] == GateCheckStatus.PASS.value


def test_doctor_reports_context_clarification_corpus_and_reliability() -> None:
    health = run_health_check(project_root=resolve_project_root())
    by_id = {c.identifier: c for c in health.components}

    assert by_id["clarification_engine"].status == "HEALTHY"
    assert by_id["context_engine"].status == "NOT_IMPLEMENTED"
    assert by_id["evaluation_corpus"].status == "HEALTHY"
    assert "ai_reliability" in by_id
