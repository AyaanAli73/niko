"""Normalize a typed or raw transcript string through the Part 6.4 Hindi/Hinglish normalizer."""

from __future__ import annotations

import argparse
import json
from typing import Sequence

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.voice.transcript_normalizer import VoiceTranscriptNormalizer


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Normalize English/Hindi/Hinglish text cleanly without execution.")
    parser.add_argument("--text", required=True, help="Raw transcript text to normalize.")
    parser.add_argument("--mode", default=None, choices=("original", "roman_hindi", "bilingual"), help="Display mode override.")
    parser.add_argument("--lang", default="auto", help="Language hint (auto | en | hi).")
    parser.add_argument("--json", action="store_true", help="Emit structured JSON output.")
    args = parser.parse_args(argv)

    snap = ConfigurationManager().load()
    norm = VoiceTranscriptNormalizer(
        config=snap.config.voice.normalization,
        preferred_browser=snap.config.applications.preferred_browser,
    )
    res = norm.normalize(args.text, language_hint=args.lang, display_mode=args.mode)
    if args.json:
        print(json.dumps(res.to_safe_dict(include_transcript_text=True), indent=2, ensure_ascii=False))
    else:
        print(f"Raw       : {res.raw_text}")
        print(f"Display   : {res.display_text}")
        print(f"Canonical : {res.canonical_command_text}")
        print(f"Status    : {res.status.value} ({res.error_code or 'ok'})")
        print(f"Slots     : {res.extracted_slots}")
        print(f"Critical  : {[f'{c.category.value}:{c.normalized_interpretation}' for c in res.critical_tokens]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
