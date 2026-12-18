"""Read-only inspector & validator for Part 9.1 AgentState transition table."""

from __future__ import annotations

import argparse
import json

from jarvis_lite.agent.state import ALLOWED_TRANSITIONS, AgentState


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Inspect Part 9.1 AgentState FSM.")
    parser.add_argument("--list", action="store_true")
    parser.add_argument("--transitions", action="store_true")
    parser.add_argument("--validate", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    states = [s.value for s in AgentState]
    transitions = {s.value: sorted(t.value for t in targets) for s, targets in ALLOWED_TRANSITIONS.items()}
    valid = set(ALLOWED_TRANSITIONS.keys()) == set(AgentState)
    payload = {"states": states, "transitions": transitions, "valid": valid}
    if args.json:
        print(json.dumps(payload, indent=2))
    else:
        print(f"AgentState count={len(states)} valid={valid}")
    return 0 if valid else 1


if __name__ == "__main__":
    raise SystemExit(main())
