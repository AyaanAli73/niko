"""Tests for the Phase 02 automation quality gate and isolated Tkinter sandbox."""

from __future__ import annotations

import json

from scripts.automation_quality_gate import run_automation_quality_gate
from scripts.automation_sandbox import run_sandbox_dry_check


def test_sandbox_dry_check_verifies_unicode_roundtrip_and_identity() -> None:
    res = run_sandbox_dry_check()
    assert res["passed"] is True
    assert res["unicode_roundtrip_verified"] is True
    assert res["identity"]["pid"] > 0
    assert res["identity"]["session_nonce"]


def test_automation_quality_gate_quick_mode_reports_genuine_pending_state() -> None:
    report = run_automation_quality_gate(mode="quick", save_report=False)
    assert report["phase"] == "02"
    assert report["part"] == "2.5"
    assert report["overall_status"] == "VERIFICATION_PENDING"
    assert report["phase_03_ready"] is False
    assert report["registered_tools"]["total"] >= 35
    assert not report["blocking_issues"]
    json.dumps(report)
