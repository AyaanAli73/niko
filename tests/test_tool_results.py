"""Tests for standardized ActionResult schema, outcomes, and partial execution contracts."""

from __future__ import annotations

import json

from jarvis_lite.tools.contracts import (
    ActionOutcome,
    ActionResult,
    ActionResultStatus,
    CleanupState,
    VerificationEvidence,
)


def test_action_result_serialization_and_distinguished_outcomes() -> None:
    ev = VerificationEvidence(
        verification_method="AUDIO_ENDPOINT_READBACK",
        required_postcondition="Observed volume within +/-1% of 40",
        observed_postcondition="40%",
        verified=True,
    )
    res = ActionResult(
        request_id="req-123",
        tool_id="audio.set_volume",
        status=ActionResultStatus.OK,
        outcome=ActionOutcome.VERIFIED,
        safe_message="Volume set to 40%.",
        observed_state={"requested_percent": 40, "actual_percent": 40},
        verification={"method": "AUDIO_ENDPOINT_READBACK", "verified": True},
        evidence=(ev,),
        duration_ms=12.5,
        side_effect_possible=True,
        cleanup_status=CleanupState.COMPLETE,
    )
    d = res.to_dict()
    assert d["schema_version"] == 1
    assert d["status"] == "ok"
    assert d["outcome"] == "VERIFIED"
    assert d["cleanup_status"] == "COMPLETE"
    assert len(d["evidence"]) == 1
    roundtrip = json.loads(res.to_json())
    assert roundtrip["tool_id"] == "audio.set_volume"
