"""Plan, verify, or safely import optional small Vosk models (never auto-downloads)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.config.paths import resolve_project_root
from jarvis_lite.voice.stt import (
    import_offline_vosk_model,
    plan_vosk_model_preparation,
    verify_vosk_assets,
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Prepare/verify optional small Vosk models (Apache-2.0).")
    parser.add_argument("--model", default=None, help="Vosk model ID (e.g. vosk-model-small-hi-0.22).")
    parser.add_argument("--plan", action="store_true", help="Show storage, compatibility & digest plan (default).")
    parser.add_argument("--verify", action="store_true", help="Verify installed Vosk model directory locally.")
    parser.add_argument("--offline-import", default="", help="Import verified local Vosk directory or .zip.")
    parser.add_argument(
        "--approve-unhashed",
        action="store_true",
        help="Explicitly approve import despite missing published upstream SHA-256.",
    )
    parser.add_argument("--json", action="store_true", help="Emit JSON output.")
    args = parser.parse_args(argv)

    root = resolve_project_root()
    cfg = ConfigurationManager(project_root=root).load().config.voice.vosk

    if args.offline_import:
        rep = import_offline_vosk_model(
            config=cfg,
            project_root=root,
            source_path=Path(args.offline_import),
            model_id=args.model,
            approve_unhashed=bool(args.approve_unhashed),
        )
        payload = rep.to_dict()
        print(json.dumps(payload, indent=2) if args.json else f"Imported Vosk {rep.model_id}: verified={rep.verified}")
        return 0 if rep.verified else 1

    if args.verify:
        rep = verify_vosk_assets(
            config=cfg,
            project_root=root,
            model_id=args.model,
            deep_hash_verify=True,
        )
        payload = rep.to_dict()
        print(json.dumps(payload, indent=2) if args.json else f"Vosk {rep.model_id}: verified={rep.verified} | issues={rep.issues}")
        return 0 if rep.verified else 1

    plan = plan_vosk_model_preparation(config=cfg, project_root=root, model_id=args.model)
    payload = plan.to_dict()
    if args.json:
        print(json.dumps(payload, indent=2))
    else:
        print(f"Vosk Plan — {plan.model_id} ({plan.language})")
        print(f"  Archive Est : {plan.archive_bytes_estimate // (1024 * 1024)} MB | Peak Temp: {plan.peak_temp_bytes_estimate // (1024 * 1024)} MB")
        print(f"  Disk OK     : {plan.enough_disk_space} | Vosk Dep Installed: {plan.vosk_dependency_installed}")
        print(f"  Digest Note : {plan.digest_provenance} (manual_approval_required={plan.requires_manual_digest_approval})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
