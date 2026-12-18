"""Synthetic and optional live screen-verification smoke test (Part 8.5)."""

from __future__ import annotations

import argparse
import json

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.vision.verification import (
    ComparisonOperator,
    ExpectationKind,
    ExpectedState,
    PostActionVerificationService,
    compare_expected_state,
)


def run_synthetic_verification_smoke() -> dict[str, object]:
    cfg = ConfigurationManager().load().config
    svc = PostActionVerificationService(config=cfg, sleep_fn=lambda _s: None)
    exp = ExpectedState(
        expectation_id="exp-smoke-1",
        request_id="req-smoke",
        session_id="smoke",
        action_id="T001",
        target_identity="apply_btn",
        expectation_kind=ExpectationKind.SAFE_LABEL_CHANGED,
        expected_value="Applied count = 1",
        comparison_operator=ComparisonOperator.EQUALS,
        approved_observation_scope="native_fixture",
        required_backend="uia",
    )
    attempts = [0]

    def _delayed_probe(e: ExpectedState):
        attempts[0] += 1
        val = "Applied count = 1" if attempts[0] >= 2 else "Applied count = 0"
        return compare_expected_state(expectation=e, observed_value=val, observation_id=f"obs-{attempts[0]}")

    res = svc.verify_postconditions(
        request_id="req-smoke",
        action_id="T001",
        expectations=[exp],
        probe_fn=_delayed_probe,
    )
    return {
        "mode": "synthetic",
        "status": "PASSED" if res.status == "VERIFIED" and res.observation_attempts == 2 else "FAILED",
        "verification_status": res.status,
        "observation_attempts": res.observation_attempts,
        "dependent_state_established": res.dependent_state_established,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Part 8.5 screen verification smoke test.")
    parser.add_argument("--synthetic", action="store_true")
    parser.add_argument("--real-windows", action="store_true")
    parser.add_argument("--local-browser-fixture", action="store_true")
    parser.add_argument("--scenario", type=str, default="delayed")
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    if args.real_windows or args.local_browser_fixture:
        payload = {"mode": "live", "status": "VERIFICATION_PENDING", "message": "Live interactive Windows/browser verification requires interactive desktop."}
        print(json.dumps(payload, indent=2) if args.json else payload["message"])
        return 3

    payload = run_synthetic_verification_smoke()
    print(json.dumps(payload, indent=2) if args.json else f"Verification Smoke: {payload['status']} (attempts={payload['observation_attempts']})")
    return 0 if payload["status"] == "PASSED" else 1


if __name__ == "__main__":
    raise SystemExit(main())
