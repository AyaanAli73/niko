"""Read-only inspector for Part 8.4 ranking, authorization, freshness & fallback policies."""

from __future__ import annotations

import argparse
import json

from jarvis_lite.config.manager import ConfigurationManager


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Inspect Part 8.4 target policies.")
    parser.add_argument("--ranking", action="store_true")
    parser.add_argument("--authorization", action="store_true")
    parser.add_argument("--freshness", action="store_true")
    parser.add_argument("--fallbacks", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    cfg = ConfigurationManager().load().config
    payload = {
        "ranking": {
            "prefer_semantic_targets": cfg.screen.targeting.prefer_semantic_targets,
            "deterministic_matching": cfg.screen.targeting.deterministic_matching,
            "allow_multilingual_aliases": cfg.screen.targeting.allow_multilingual_aliases,
            "allow_fuzzy_suggestions": cfg.screen.targeting.allow_fuzzy_suggestions,
            "allow_fuzzy_execution": cfg.screen.targeting.allow_fuzzy_execution,
        },
        "authorization": {
            "execution_mode": cfg.screen.execution.execution_mode,
            "enable_semantic_clicking": cfg.screen.execution.enable_semantic_clicking,
            "enable_uia_invoke": cfg.screen.execution.enable_uia_invoke,
            "allow_automatic_model_execution": cfg.screen.execution.allow_automatic_model_execution,
        },
        "freshness": {
            "selection_ttl_seconds": cfg.screen.targeting.selection_ttl_seconds,
            "require_fresh_identity": cfg.screen.targeting.require_fresh_identity,
            "require_fresh_geometry": cfg.screen.targeting.require_fresh_geometry,
            "require_foreground_target": cfg.screen.execution.require_foreground_target,
        },
        "fallbacks": {
            "allow_ocr_only_execution": cfg.screen.targeting.allow_ocr_only_execution,
            "allow_coordinate_fallback": cfg.screen.targeting.allow_coordinate_fallback,
            "max_mutation_retries": cfg.screen.execution.max_mutation_retries,
        },
    }
    if args.json:
        print(json.dumps(payload, indent=2))
    else:
        print(json.dumps(payload))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
