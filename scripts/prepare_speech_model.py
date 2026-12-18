"""CLI tool for planning, downloading, offline importing, and verifying Whisper Tiny + whisper.cpp assets."""

from __future__ import annotations

import argparse
import dataclasses
import json
import sys
from pathlib import Path
from typing import Sequence

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.voice.recognition.asset_manager import (
    download_and_install_stt_assets,
    import_offline_stt_assets,
    plan_stt_asset_preparation,
    verify_stt_assets,
)
from jarvis_lite.voice.recognition.errors import SttError


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Plan, verify, download (explicit opt-in only), or import offline Whisper STT assets."
    )
    parser.add_argument("--plan", action="store_true", help="Inspect storage, CPU, and missing assets without modifying disk (default).")
    parser.add_argument("--verify", action="store_true", help="Verify installed GGML model & whisper-cli.exe SHA-256 integrity.")
    parser.add_argument("--download", action="store_true", help="Explicitly download missing approved Whisper Tiny / whisper.cpp assets.")
    parser.add_argument("--offline-import", action="store_true", help="Verify and install locally staged model & runtime archive offline.")
    parser.add_argument("--model-file", default=None, help="Path to local ggml-tiny*.bin for --offline-import.")
    parser.add_argument("--runtime-zip", default=None, help="Path to local whisper-bin-x64.zip for --offline-import.")
    parser.add_argument("--model-id", default=None, help="Override configured model_id for planning/preparation.")
    parser.add_argument("--json", action="store_true", help="Output structured JSON.")
    args = parser.parse_args(argv)

    mgr = ConfigurationManager()
    snap = mgr.load()
    cfg = snap.config.voice.stt
    if args.model_id:
        cfg = dataclasses.replace(cfg, model_id=args.model_id)
    root = mgr.get_paths().project_root

    if not (args.plan or args.verify or args.download or args.offline_import):
        args.plan = True

    try:
        if args.download:
            ver = download_and_install_stt_assets(config=cfg, project_root=root, download_authorized=True)
            out = {"action": "download", "verification": ver.to_dict()}
            if args.json:
                print(json.dumps(out, indent=2))
            else:
                print(f"[OK] Downloaded & verified {cfg.model_id}: {ver.message}")
            return 0 if ver.verified else 1

        if args.offline_import:
            ver = import_offline_stt_assets(
                config=cfg,
                project_root=root,
                model_source=Path(args.model_file) if args.model_file else None,
                runtime_zip_source=Path(args.runtime_zip) if args.runtime_zip else None,
            )
            out = {"action": "offline_import", "verification": ver.to_dict()}
            if args.json:
                print(json.dumps(out, indent=2))
            else:
                print(f"[OK] Offline-imported & verified {cfg.model_id}: {ver.message}")
            return 0 if ver.verified else 1

        if args.verify:
            ver = verify_stt_assets(config=cfg, project_root=root, deep_hash_verify=True)
            out = {"action": "verify", "verification": ver.to_dict()}
            if args.json:
                print(json.dumps(out, indent=2))
            else:
                tag = "[VERIFIED]" if ver.verified else f"[MISSING/FAILED:{ver.error_code}]"
                print(f"{tag} {ver.message}")
            return 0 if ver.verified else 1

        plan = plan_stt_asset_preparation(config=cfg, project_root=root)
        out = {"action": "plan", "plan": plan.to_dict()}
        if args.json:
            print(json.dumps(out, indent=2))
        else:
            dl_mb = plan.expected_download_bytes / (1024 * 1024)
            free_gb = plan.free_disk_bytes / (1024 * 1024 * 1024)
            print(
                f"STT Asset Plan [{plan.model_id}]: missing={list(plan.missing_assets) or 'none'} | "
                f"download={dl_mb:.2f} MiB | free_disk={free_gb:.2f} GiB | "
                f"storage_ok={plan.storage_sufficient} | cpu_ok={plan.cpu_compatible}"
            )
            for reason in plan.reasons:
                print(f" - {reason}")
        return 0 if (plan.cpu_compatible and plan.storage_sufficient) else 1
    except SttError as exc:
        if args.json:
            print(json.dumps({"action": "error", "error": exc.to_dict()}, indent=2))
        else:
            print(f"[ERROR:{exc.code}] {exc.message}", file=sys.stderr)
            if exc.remediation:
                print(f"Remediation: {exc.remediation}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
