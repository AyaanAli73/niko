"""Read-only diagnostics inspector for JARVIS Lite Part 6.3 offline Speech Recognition."""

from __future__ import annotations

import argparse
import json
from typing import Sequence

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.core.resource_budget import ResourceBudgetManager
from jarvis_lite.voice.stt import collect_stt_diagnostics


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Inspect Part 6.3 offline STT health without loading models or opening mics.")
    parser.add_argument("--status", action="store_true", help="Show overall STT status summary.")
    parser.add_argument("--assets", action="store_true", help="Show asset verification details.")
    parser.add_argument("--runtime", action="store_true", help="Show CPU compatibility & manifest runtime metadata.")
    parser.add_argument("--languages", action="store_true", help="Show supported recognition languages.")
    parser.add_argument("--resources", action="store_true", help="Show ResourceBudgetManager admission for Whisper.")
    parser.add_argument("--policies", action="store_true", help="Show locked STT privacy and preview-only flags.")
    parser.add_argument("--deep-verify", action="store_true", help="Verify streaming SHA-256 on installed files (still read-only).")
    parser.add_argument("--json", action="store_true", help="Print JSON output.")
    args = parser.parse_args(argv)

    mgr = ConfigurationManager()
    snap = mgr.load()
    root = mgr.get_paths().project_root
    budget = ResourceBudgetManager(snap.config.performance, target_dir=root)
    diag = collect_stt_diagnostics(
        config=snap.config,
        project_root=root,
        budget_manager=budget,
        deep_hash_verify=args.deep_verify,
    )

    if args.json:
        if any((args.assets, args.runtime, args.languages, args.resources, args.policies, args.status)):
            subset: dict[str, object] = {"component": diag["component"], "overall_status": diag["overall_status"]}
            if args.status:
                subset["enabled"] = diag["enabled"]
                subset["provider_id"] = diag["provider_id"]
                subset["model_id"] = diag["model_id"]
                subset["language"] = diag["language"]
            if args.assets:
                subset["verification"] = diag["verification"]
                subset["preparation_plan"] = diag["preparation_plan"]
                subset["local_receipt"] = diag["local_receipt"]
            if args.runtime:
                subset["cpu"] = diag["cpu"]
                subset["manifest"] = diag["manifest"]
                subset["threads"] = diag["threads"]
                subset["use_gpu"] = diag["use_gpu"]
            if args.languages:
                subset["language"] = diag["language"]
                subset["supported_languages"] = diag["supported_languages"]
                subset["translate"] = diag["translate"]
            if args.resources:
                subset["resource_admission"] = diag["resource_admission"]
            if args.policies:
                subset["privacy_locks"] = diag["privacy_locks"]
                subset["preview_only"] = diag["preview_only"]
            print(json.dumps(subset, indent=2))
        else:
            print(json.dumps(diag, indent=2))
        return 0

    print(
        f"Speech Recognition (Part 6.3): status={diag['overall_status']} | enabled={diag['enabled']} | "
        f"model={diag['model_id']} | lang={diag['language']} | cpu_ok={diag['cpu']['compatible']}"
    )
    print(f"Assets: {diag['verification']['message']}")
    print(f"Languages: {diag['supported_languages']} (translate={diag['translate']})")
    print(f"Privacy Locks: {diag['privacy_locks']}")
    if diag.get("resource_admission"):
        print(f"Resource Admission: {diag['resource_admission']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
