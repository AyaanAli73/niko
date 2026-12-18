"""Inspect Part 7.1 TTS status, Python 3.14 dependencies, assets, SAPI voices, and privacy."""

from __future__ import annotations

import argparse
import json
import sys

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.config.paths import resolve_project_root
from jarvis_lite.voice.synthesis import collect_tts_diagnostics


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Inspect Phase 07 Part 7.1 offline TTS diagnostics (read-only).")
    parser.add_argument("--status", action="store_true")
    parser.add_argument("--dependencies", action="store_true")
    parser.add_argument("--assets", action="store_true")
    parser.add_argument("--providers", action="store_true")
    parser.add_argument("--languages", action="store_true")
    parser.add_argument("--resources", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    root = resolve_project_root()
    cfg = ConfigurationManager(project_root=root).load().config
    diag = collect_tts_diagnostics(config=cfg, project_root=root, deep_hash_verify=bool(args.assets))

    if args.json:
        print(json.dumps(diag, indent=2))
        return 0

    print("JARVIS Lite — Offline Text-to-Speech Diagnostics (Part 7.1)")
    print(f"Overall Status : {diag['overall_status']} | Enabled: {diag['enabled']} | Mode: {diag['configured_provider_mode']}")
    print(f"Adapter Note   : {diag['kokoro_adapter_decision']}")
    print(f"SAPI Voices    : {diag['sapi']['voice_count']} (Hindi SAPI installed: {diag['sapi']['hindi_voice_installed']})")
    if args.dependencies:
        print(f"Dependencies   : {diag['dependencies']}")
    if args.assets:
        print(f"Verification   : {diag['verification']}")
    if args.providers or args.languages:
        print(f"Providers      : {diag['providers']}")
    if args.resources:
        print(f"Output Devices : {diag['output_devices_count']} | Privacy Locks: {diag['privacy_locks']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
