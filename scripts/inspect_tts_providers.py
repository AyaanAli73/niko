"""Inspect Part 7.5 TTS providers, language support, qualification, and fallback chain (read-only)."""

from __future__ import annotations

import argparse
import json
import sys

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.config.paths import resolve_project_root
from jarvis_lite.voice.synthesis import (
    FallbackPolicyCoordinator,
    ProviderQualificationRegistry,
    TtsProviderRegistry,
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Inspect Phase 07 Part 7.5 TTS providers and qualification.")
    parser.add_argument("--list", action="store_true")
    parser.add_argument("--status", action="store_true")
    parser.add_argument("--qualification", action="store_true")
    parser.add_argument("--languages", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    root = resolve_project_root()
    cfg = ConfigurationManager(project_root=root).load().config
    reg = TtsProviderRegistry(config=cfg, project_root=root)
    q_reg = ProviderQualificationRegistry(config=cfg, project_root=root)
    records = q_reg.build_records()
    fb = FallbackPolicyCoordinator(config=cfg)
    chains = {
        lang: fb.select_provider(requested_language=lang, records=records).__dict__
        for lang in ("en-gb", "hi-in", "hinglish")
    }

    payload = {
        "providers": reg.summary(),
        "qualification": {k: v.to_dict() for k, v in records.items()},
        "fallback_chains": chains,
    }
    if args.json:
        print(json.dumps(payload, indent=2))
        return 0

    print("JARVIS Lite — TTS Provider Qualification (Part 7.5)")
    for pid, rec in records.items():
        print(
            f"  {pid:14s} | status={rec.qualification_status.value:26s} | "
            f"langs={list(rec.supported_languages)} | listen={rec.listening_evidence}"
        )
    if args.languages:
        for lang, dec in chains.items():
            print(f"  {lang:8s} -> selected={dec['selected_provider']} | chain={list(dec['fallback_chain'])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
