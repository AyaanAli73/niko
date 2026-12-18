"""Inspect eSpeak NG phonemes & verify exact Kokoro 115-token vocabulary coverage (no playback)."""

from __future__ import annotations

import argparse
import json
import sys

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.config.paths import resolve_project_root
from jarvis_lite.voice.synthesis.asset_manager import extract_kokoro_vocab
from jarvis_lite.voice.text_normalization.phoneme_processor import phonemize_and_validate_segment


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Inspect real eSpeak NG phonemes and Kokoro vocab tokens.")
    parser.add_argument("--text", required=True, help="Normalized or plain text to phonemize.")
    parser.add_argument("--language", default="en-gb", help="Frontend language: en-gb, en-us, or hi-in.")
    parser.add_argument("--voice", default="", help="Optional voice ID note.")
    parser.add_argument("--validate-vocabulary", action="store_true", help="Require verified Kokoro tokenizer/vocab match.")
    parser.add_argument("--json", action="store_true", help="Emit JSON output.")
    args = parser.parse_args(argv)

    root = resolve_project_root()
    _ = ConfigurationManager(project_root=root).load().config
    cfg_p = (root / "models" / "tts" / "kokoro" / "config.json").resolve()
    tok_p = (root / "models" / "tts" / "kokoro" / "tokenizer.json").resolve()
    vocab, src_name, err = extract_kokoro_vocab(cfg_p, tok_p) if cfg_p.is_file() else (None, "missing", "config.json missing")
    if vocab is None:
        print(json.dumps({"valid": False, "error": err or "Vocab missing"}, indent=2) if args.json else f"Vocab unavailable: {err}")
        return 1

    lang = args.language.strip().lower()
    if lang == "hi":
        lang = "hi-in"
    elif lang == "en":
        lang = "en-gb"
    rep = phonemize_and_validate_segment(text=args.text, language_tag=lang, vocab=vocab)
    payload = rep.to_dict()
    payload["vocab_source"] = src_name
    payload["voice"] = args.voice
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(f"Frontend: {rep.frontend_name} | Valid: {rep.valid} | Tokens: {rep.content_token_count}/{rep.max_context_tokens}")
        print(f"Phonemes: {rep.phonemes}")
        if rep.rejected_symbols:
            print(f"Rejected: {rep.rejected_symbols}")
    if args.validate_vocabulary and not rep.valid:
        return 1
    return 0 if rep.valid else 1


if __name__ == "__main__":
    sys.exit(main())
