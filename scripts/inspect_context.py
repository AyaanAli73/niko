"""Developer CLI to inspect Part 9.3 short-term conversational context & follow-up resolution."""

from __future__ import annotations

import argparse
import json
import sys

from niko.agent.context.manager import ContextManager
from niko.config import ConfigurationManager


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Inspect Part 9.3 conversational context.")
    parser.add_argument("--resolve", help="Resolve a follow-up phrase without executing.", default=None)
    parser.add_argument("--clear", action="store_true", help="Clear ephemeral context.")
    args = parser.parse_args(argv)

    cfg = ConfigurationManager().load().config
    mgr = ContextManager(config=cfg)
    if args.clear:
        cleared = mgr.clear_context()
        print(json.dumps({"cleared": cleared, "status": mgr.get_status()}, indent=2))
        return 0
    if args.resolve is not None:
        res = mgr.resolve_user_input(args.resolve)
        print(
            json.dumps(
                {
                    "resolution_status": res.resolution_status.value,
                    "source": res.source,
                    "used_model": res.used_model,
                    "grounded_instruction": res.grounded_instruction,
                    "clarification_question": res.clarification_question,
                    "diagnostic_message": res.diagnostic_message,
                    "elapsed_ms": res.elapsed_ms,
                },
                indent=2,
                ensure_ascii=False,
            )
        )
        return 0

    print(json.dumps(mgr.get_status(), indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
