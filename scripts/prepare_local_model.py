"""Explicitly controlled preparation, verification, offline import, and download tool for local AI assets."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from jarvis_lite.brain.local_model.asset_manager import build_asset_plan, prepare_and_install_assets  # noqa: E402
from jarvis_lite.brain.local_model.errors import LocalModelError  # noqa: E402
from jarvis_lite.brain.local_model.integrity import verify_all_assets  # noqa: E402
from jarvis_lite.brain.local_model.manifest import load_manifest  # noqa: E402
from jarvis_lite.config.manager import ConfigurationManager  # noqa: E402
from jarvis_lite.config.paths import resolve_project_root  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Prepare and verify local Qwen2.5-0.5B GGUF & llama.cpp assets.")
    parser.add_argument("--check", action="store_true", help="Check current asset presence without SHA-256 verification.")
    parser.add_argument("--plan", action="store_true", help="Show storage & download plan cleanly (default read-only mode).")
    parser.add_argument("--verify", action="store_true", help="Verify installed files against trusted SHA-256 hashes.")
    parser.add_argument("--download", action="store_true", help="Explicitly authorize HTTPS download of missing assets.")
    parser.add_argument("--offline-import", action="store_true", help="Import verified local GGUF / runtime ZIP offline.")
    parser.add_argument("--model-file", type=str, default=None, help="Path to local GGUF file for --offline-import.")
    parser.add_argument("--runtime-zip", type=str, default=None, help="Path to local llama.cpp CPU ZIP for --offline-import.")
    parser.add_argument("--keep-archive", action="store_true", help="Preserve downloaded runtime ZIP archive after extraction.")
    parser.add_argument("--json", action="store_true", help="Output machine-readable JSON.")
    args = parser.parse_args(argv)

    root = resolve_project_root()
    cm = ConfigurationManager(project_root=root)
    cfg = cm.load().config
    mpath = Path(cfg.ai.manifest_path)
    if not mpath.is_absolute():
        mpath = (root / mpath).resolve()

    try:
        manifest = load_manifest(mpath)
        if args.verify:
            ver = verify_all_assets(project_root=root, manifest=manifest)
            out = {"mode": "verify", "verification": ver.to_dict()}
            if args.json:
                print(json.dumps(out, indent=2))
            else:
                print(f"Verified={ver.all_verified} errors={list(ver.errors)}")
            return 0 if ver.all_verified else 1

        if args.offline_import:
            if not args.model_file and not args.runtime_zip:
                print("Error: --offline-import requires --model-file and/or --runtime-zip.", file=sys.stderr)
                return 2
            plan = prepare_and_install_assets(
                project_root=root,
                manifest=manifest,
                download_authorized=False,
                offline_model_source=Path(args.model_file) if args.model_file else None,
                offline_runtime_zip=Path(args.runtime_zip) if args.runtime_zip else None,
                keep_archive=args.keep_archive,
            )
            out = {"mode": "offline_import", "plan": plan.to_dict()}
            if args.json:
                print(json.dumps(out, indent=2))
            else:
                print(f"Offline import complete. Missing assets remaining: {list(plan.missing_assets)}")
            return 0 if not plan.missing_assets else 1

        if args.download:
            plan = prepare_and_install_assets(
                project_root=root,
                manifest=manifest,
                download_authorized=True,
                keep_archive=args.keep_archive,
            )
            out = {"mode": "download", "plan": plan.to_dict()}
            if args.json:
                print(json.dumps(out, indent=2))
            else:
                print(f"Assets prepared. Missing={list(plan.missing_assets)}")
            return 0 if not plan.missing_assets else 1

        # Default read-only --plan / --check
        plan = build_asset_plan(project_root=root, manifest=manifest)
        out = {
            "mode": "check" if args.check else "plan",
            "model_id": manifest.model_id,
            "plan": plan.to_dict(),
            "download_url": manifest.download_url,
            "runtime_download_url": manifest.runtime_download_url,
        }
        if args.json:
            print(json.dumps(out, indent=2))
        else:
            print(f"Model ID            : {manifest.model_id}")
            print(f"Missing Assets      : {list(plan.missing_assets)}")
            print(f"Expected Download   : {plan.expected_download_bytes / (1024**2):.2f} MiB")
            print(f"Expected Installed  : {plan.expected_installed_bytes / (1024**2):.2f} MiB")
            print(f"Free Disk Space     : {plan.free_disk_bytes / (1024**3):.2f} GiB (sufficient={plan.storage_sufficient})")
            if plan.missing_assets:
                print("Run with --download only when ready to download missing verified assets.")
        return 0
    except LocalModelError as exc:
        if args.json:
            print(json.dumps({"error": exc.error_code, "message": str(exc)}, indent=2))
        else:
            print(f"Error [{exc.error_code}]: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
