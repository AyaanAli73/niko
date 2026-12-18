"""Read-only CLI inspector for JARVIS Lite Part 6.4 Hindi & Hinglish normalization capabilities."""

from __future__ import annotations

import argparse
import json
from typing import Sequence

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.voice.voice_router import collect_voice_normalization_diagnostics


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Inspect Part 6.4 transcript normalizer status and dictionaries (read-only).")
    parser.add_argument("--json", action="store_true", help="Emit JSON report.")
    args = parser.parse_args(argv)

    snap = ConfigurationManager().load()
    diag = collect_voice_normalization_diagnostics(snap.config)
    if args.json:
        print(json.dumps(diag, indent=2))
    else:
        print(
            f"Voice Normalizer (Part 6.4): status={diag['overall_status']} | enabled={diag['enabled']} | "
            f"display_mode={diag['display_mode']} | scripts={diag['supported_scripts']} | "
            f"hindi_numbers={diag['hindi_number_words_count']} | fuzzy_exec={diag['allow_fuzzy_execution']}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
