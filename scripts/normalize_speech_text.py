"""CLI tool to normalize assistant text for speech without playing audio or running actions."""

from __future__ import annotations

import argparse
import dataclasses
import json
import sys

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.config.paths import resolve_project_root
from jarvis_lite.voice.normalizer import SpeechNormalizer


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Normalize text into speech-ready Hindi/English/Hinglish form.")
    parser.add_argument("--text", required=True, help="Input assistant response text.")
    parser.add_argument("--language", default="", help="Language hint: en, en-us, hi, hinglish, or auto.")
    parser.add_argument("--strategy", default="", help="Code-switching strategy override.")
    parser.add_argument("--show-edits", action="store_true", help="Display transformation edits and protected spans.")
    parser.add_argument("--json", action="store_true", help="Emit JSON output.")
    args = parser.parse_args(argv)

    root = resolve_project_root()
    cfg = ConfigurationManager(project_root=root).load().config
    norm = SpeechNormalizer(config=cfg, project_root=root)
    res = norm.normalize(
        args.text,
        language=args.language,
        strategy_override=args.strategy,
    )
    if args.json:
        print(json.dumps(res.to_safe_dict(include_text=True), ensure_ascii=False, indent=2))
    else:
        print(f"Original     : {res.original_text}")
        print(f"Speech-Ready : {res.speech_ready_text}")
        print(f"Language     : pref={res.language_preference} | detected={res.detected_language} | strategy={res.selected_strategy.value}")
        print(f"Privacy      : {res.privacy_status.value} | Semantic OK: {res.semantic_preserved}")
        if args.show_edits:
            for e in res.edits:
                print(f"  Edit [{e.rule_id}]: {e.source_text!r} -> {e.replacement_text!r}")
            for p in res.protected_spans:
                print(f"  Protected [{p.kind}]: span={p.start}..{p.end}")
    return 0 if res.semantic_preserved else 1


if __name__ == "__main__":
    _ = dataclasses.asdict
    sys.exit(main())
