"""Inspect registered Phase 06 speech recognition providers cleanly (read-only)."""

from __future__ import annotations

import argparse
import json
import sys

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.config.paths import resolve_project_root
from jarvis_lite.voice.stt import collect_stt_providers_diagnostics


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Inspect speech recognition providers (Whisper & optional Vosk).")
    parser.add_argument("--list", action="store_true", help="List all registered providers.")
    parser.add_argument("--status", action="store_true", help="Show provider status details (default).")
    parser.add_argument("--json", action="store_true", help="Emit JSON output.")
    args = parser.parse_args(argv)

    root = resolve_project_root()
    cfg = ConfigurationManager(project_root=root).load().config
    summary = collect_stt_providers_diagnostics(config=cfg, project_root=root)

    if args.json:
        print(json.dumps(summary, indent=2))
        return 0

    print("JARVIS Lite — Speech Recognition Providers")
    print(f"Default Provider : {summary['default_provider']}")
    print(f"Selection Mode   : {summary['selection_mode']} (auto_fallback={summary['automatic_fallback']})")
    for p in summary["providers"]:
        print(
            f"  - {p['provider_id']}: state={p['state']} | enabled={p['enabled']} | "
            f"langs={p['supported_languages']} | hinglish={p['supports_multilingual_hinglish']} | "
            f"deps={p['dependencies_satisfied']} | verified={p['asset_verified']} | model={p['model_id']}"
        )
        if args.status and p.get("dependency_note"):
            print(f"      note: {p['dependency_note']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
