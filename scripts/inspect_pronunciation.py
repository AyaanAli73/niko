"""Inspect & validate reviewed brand, technical term, and user pronunciation dictionaries."""

from __future__ import annotations

import argparse
import dataclasses
import json
import sys

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.config.paths import resolve_project_root
from jarvis_lite.voice.text_normalization.pronunciation_lexicon import (
    PronunciationLexiconEngine,
    load_pronunciation_lexicons,
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Inspect TTS pronunciation lexicons and validate rules.")
    parser.add_argument("--term", default="", help="Look up pronunciation entries for a term/alias.")
    parser.add_argument("--language", default="", help="Optional language filter ('en' or 'hi').")
    parser.add_argument("--list", action="store_true", help="List loaded entries.")
    parser.add_argument("--validate", action="store_true", help="Validate lexicon integrity strictly.")
    parser.add_argument("--json", action="store_true", help="Emit JSON output.")
    args = parser.parse_args(argv)

    root = resolve_project_root()
    p_cfg = ConfigurationManager(project_root=root).load().config.voice.tts.pronunciation
    loaded = load_pronunciation_lexicons(config=p_cfg, project_root=root, fail_on_invalid_overrides=False)
    engine = PronunciationLexiconEngine(loaded)

    items = list(loaded.entries)
    if args.term:
        q = args.term.strip().lower()
        items = [e for e in items if e.term.lower() == q or any(a.lower() == q for a in e.aliases)]
    if args.language:
        lk = args.language.strip().lower()[:2]
        items = [e for e in items if e.language == lk]

    payload = {
        "revision": loaded.revision,
        "total_entries": len(loaded.entries),
        "app_registry_brands_count": len(loaded.app_registry_brands),
        "validation_errors": list(loaded.validation_errors),
        "matched_count": len(items),
        "entries": [dataclasses.asdict(e) for e in (items if (args.list or args.term) else items[:15])],
    }
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(f"Lexicon Revision: {loaded.revision} | Entries: {len(loaded.entries)} | Errors: {len(loaded.validation_errors)}")
        for e in payload["entries"]:
            print(f"  [{e['language']}] {e['term']} -> {e['spoken_text']} ({e['match_mode']})")
    if args.validate and loaded.validation_errors:
        return 1
    _ = engine
    return 0


if __name__ == "__main__":
    sys.exit(main())
