"""Tests for Final Phase 07 Quality Gate honesty & exit codes."""

from __future__ import annotations

import json

from scripts import tts_quality_gate


def test_quality_gate_quick_reports_verification_pending_without_human_ratings(capsys) -> None:
    code = tts_quality_gate.main(["--quick", "--json"])
    out = json.loads(capsys.readouterr().out)
    assert code == 3
    assert out["overall_status"] == "VERIFICATION_PENDING"
    assert out["phase_07_complete"] is False
    assert out["phase_08_ready"] is False
    assert out["semantic_integrity_results"]["passed"] == out["semantic_integrity_results"]["total"]
    assert out["pronunciation_results"]["passed"] == out["pronunciation_results"]["total"]
