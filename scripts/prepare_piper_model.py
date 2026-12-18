"""Plan or verify optional Piper TTS voice assets (no automatic downloads)."""

from __future__ import annotations

import argparse
import json
import sys

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.config.paths import resolve_project_root
from jarvis_lite.voice.synthesis.piper_provider import (
    probe_piper_dependencies,
    verify_piper_assets,
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Plan or verify optional Piper TTS assets.")
    parser.add_argument("--plan", action="store_true")
    parser.add_argument("--verify", action="store_true")
    parser.add_argument("--download", action="store_true")
    parser.add_argument("--offline-import", default="")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    root = resolve_project_root()
    cfg = ConfigurationManager(project_root=root).load().config
    deps_ok, deps_compat, dep_note = probe_piper_dependencies()
    assets_ok, asset_msg, asset_info = verify_piper_assets(
        config=cfg.voice.tts.piper,
        project_root=root,
        deep_hash=bool(args.verify),
    )

    if args.download:
        payload = {
            "status": "APPROVAL_REQUIRED",
            "message": "Automatic Piper downloads are disabled by policy; install piper-tts==1.9.2 and approved voice models explicitly.",
        }
        print(json.dumps(payload, indent=2) if args.json else payload["message"])
        return 3

    payload = {
        "piper_enabled": cfg.voice.tts.piper.enabled,
        "dependencies_installed": deps_ok,
        "python_314_compatible": deps_compat,
        "dependency_note": dep_note,
        "assets_verified": assets_ok,
        "asset_message": asset_msg,
        "asset_info": asset_info,
        "manifest_path": str(root / "models" / "tts" / "piper" / "manifest.example.json"),
        "requirements_path": str(root / "requirements" / "voice-piper.txt"),
    }
    if args.json:
        print(json.dumps(payload, indent=2))
    else:
        print("JARVIS Lite — Optional Piper Asset Planner (Part 7.5)")
        print(f"  Enabled: {payload['piper_enabled']} | Deps: {dep_note}")
        print(f"  Assets : {asset_msg}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
