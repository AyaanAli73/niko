"""Non-destructive inspector CLI for browser failure categories, error codes, and recovery policies."""

from __future__ import annotations

import argparse
import json
from typing import Any

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.config.paths import resolve_project_root
from jarvis_lite.tools.browser_control.reliability.errors import RELIABILITY_ERROR_CODES
from jarvis_lite.tools.browser_control.reliability.models import (
    FailureCategory,
    OperationStage,
    PageStateClassification,
    RecoveryDecisionType,
)


def collect_failure_catalog() -> dict[str, Any]:
    root = resolve_project_root()
    cfg = ConfigurationManager(project_root=root).load().config
    return {
        "schema_version": "1.0",
        "part": "Phase 03, Part 3.5 — Browser Failure Catalog",
        "categories": [c.value for c in FailureCategory],
        "error_codes": sorted(RELIABILITY_ERROR_CODES),
        "operation_stages": [s.value for s in OperationStage],
        "page_states": [p.value for p in PageStateClassification],
        "recovery_decisions": [r.value for r in RecoveryDecisionType],
        "recovery_policies": {
            "max_read_only_retries": cfg.browser_reliability.max_read_only_retries,
            "max_mutation_retries": cfg.browser_reliability.max_mutation_retries,
            "read_only_retry_delay_ms": cfg.browser_reliability.read_only_retry_delay_ms,
            "automatic_browser_restart": cfg.browser_reliability.automatic_browser_restart,
            "automatic_replay_after_timeout": cfg.browser_reliability.automatic_replay_after_timeout,
            "automatic_retry_after_rate_limit": cfg.browser_reliability.automatic_retry_after_rate_limit,
            "handover_expiry_seconds": cfg.browser_reliability.handover_expiry_seconds,
        },
        "limitations": [
            "OS DNS getaddrinfo calls cannot always be forcefully cancelled mid-syscall on Windows.",
            "HTTP 200 can still carry login/consent/CAPTCHA pages; page-level landmarks are checked.",
        ],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Inspect JARVIS Lite browser failure classification & policies.")
    parser.add_argument("--codes", action="store_true", help="List Part 3.5 reliability error codes.")
    parser.add_argument("--categories", action="store_true", help="List failure categories.")
    parser.add_argument("--recovery-policies", action="store_true", help="Show active recovery policies.")
    parser.add_argument("--json", action="store_true", help="Emit JSON output.")
    args = parser.parse_args(argv)

    rep = collect_failure_catalog()
    if args.json:
        print(json.dumps(rep, indent=2))
        return 0
    print("JARVIS Lite — Browser Failure & Recovery Reference")
    if args.categories or not (args.codes or args.recovery_policies):
        print(f"Categories ({len(rep['categories'])}): {', '.join(rep['categories'])}")
    if args.codes or not (args.categories or args.recovery_policies):
        print(f"Error Codes ({len(rep['error_codes'])}): {', '.join(rep['error_codes'])}")
    if args.recovery_policies or not (args.codes or args.categories):
        print(f"Recovery Policies: {rep['recovery_policies']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
