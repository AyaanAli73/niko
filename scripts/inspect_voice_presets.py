"""Inspect configured VoicePreset definitions & asset availability (read-only)."""

from __future__ import annotations

import argparse
import json
import sys

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.config.paths import resolve_project_root
from jarvis_lite.voice.synthesis import VoicePresetRegistry, verify_tts_assets


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="List and check Part 7.1 reviewed voice presets.")
    parser.add_argument("--list", action="store_true", help="List all presets (default).")
    parser.add_argument("--available", action="store_true", help="Filter to locally available presets.")
    parser.add_argument("--language", default="", help="Filter by language prefix (e.g. hi or en).")
    parser.add_argument("--json", action="store_true", help="Emit JSON.")
    args = parser.parse_args(argv)

    root = resolve_project_root()
    kcfg = ConfigurationManager(project_root=root).load().config.voice.tts.kokoro
    reg = VoicePresetRegistry(presets_path=(root / kcfg.presets_path).resolve())
    presets = reg.list_presets(language_filter=args.language or None)
    ver = verify_tts_assets(config=kcfg, project_root=root, deep_hash_verify=False)

    items = []
    for p in presets:
        installed = True if p.provider_id == "windows_sapi" else (ver.verified and p.voice_id in ver.verified_voices)
        if args.available and not installed:
            continue
        row = p.to_dict()
        row["installed_and_verified"] = installed
        items.append(row)

    if args.json:
        print(json.dumps({"presets": items, "kokoro_assets_verified": ver.verified}, indent=2))
        return 0

    for row in items:
        print(
            f"  - {row['preset_id']}: voice={row['voice_id']} | lang={row['language']} | "
            f"provider={row['provider_id']} | installed={row['installed_and_verified']}"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
