"""Read-only inspector for Part 8.5 screen verification policies & limitations."""

from __future__ import annotations

import argparse
import json

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.vision.diagnostics import collect_vision_diagnostics
from jarvis_lite.vision.verification.models import ComparisonOperator, ExpectationKind


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Inspect Part 8.5 screen verification.")
    parser.add_argument("--status", action="store_true")
    parser.add_argument("--postconditions", action="store_true")
    parser.add_argument("--policies", action="store_true")
    parser.add_argument("--limitations", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    cfg = ConfigurationManager().load().config
    diag = collect_vision_diagnostics(config=cfg)
    payload = {
        "verification": diag.get("verification", {}),
        "limitations": diag.get("limitations", {}),
        "supported_postconditions": [k.value for k in ExpectationKind],
        "supported_operators": [op.value for op in ComparisonOperator],
    }
    if args.json:
        print(json.dumps(payload, indent=2))
    else:
        v = payload["verification"]
        print(f"Verification enabled={v.get('enabled')} retries={v.get('maximum_mutation_retries')} timeout_s={v.get('verification_timeout_seconds')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
