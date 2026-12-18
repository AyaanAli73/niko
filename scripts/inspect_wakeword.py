"""Inspect Part 6.5 optional Hey Jarvis wake-word dependencies, assets, and privacy policies."""

from __future__ import annotations

import argparse
import json
import sys

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.config.paths import resolve_project_root
from jarvis_lite.core.resource_budget import ResourceBudgetManager
from jarvis_lite.voice.wakeword import collect_wakeword_diagnostics


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Inspect optional wake-word readiness, ONNX assets, and privacy policies.")
    parser.add_argument("--status", action="store_true", help="Show wake-word readiness summary.")
    parser.add_argument("--assets", action="store_true", help="Inspect verified ONNX assets & license notice.")
    parser.add_argument("--policies", action="store_true", help="Inspect privacy, debounce, cooldown & authorization locks.")
    parser.add_argument("--json", action="store_true", help="Emit JSON output.")
    args = parser.parse_args(argv)

    root = resolve_project_root()
    cfg = ConfigurationManager(project_root=root).load().config
    budget = ResourceBudgetManager(cfg.performance, target_dir=root)
    diag = collect_wakeword_diagnostics(
        config=cfg,
        project_root=root,
        budget_manager=budget,
        deep_hash_verify=bool(args.assets),
    )

    if args.json:
        print(json.dumps(diag, indent=2))
        return 0

    print("JARVIS Lite — Optional Hey Jarvis Wake Word")
    print(f"Status: {diag['overall_status']} | Default Mode: {diag['default_activation_mode']} | Enabled: {diag['enabled']}")
    print(f"Deps  : {diag['dependencies']}")
    if args.assets:
        print(f"Assets: {diag['verification']}")
        print(f"Plan  : {diag['preparation_plan']}")
    if args.policies or (not args.assets and not args.status):
        print(f"Policy: {diag['policies']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
