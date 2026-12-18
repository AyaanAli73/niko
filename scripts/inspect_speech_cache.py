"""Inspect, verify, clear, or prewarm the Part 7.4 bounded speech cache."""

from __future__ import annotations

import argparse
import json
import sys

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.config.paths import resolve_project_root
from jarvis_lite.core.resource_budget import ResourceBudgetManager
from jarvis_lite.voice.cache import STATIC_PHRASE_ALLOWLIST
from jarvis_lite.voice.synthesis import SpeechRequest
from jarvis_lite.voice.tts import SpeechSynthesisService


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Inspect and manage Phase 07 Part 7.4 speech cache.")
    parser.add_argument("--status", action="store_true")
    parser.add_argument("--verify", action="store_true")
    parser.add_argument("--statistics", action="store_true")
    parser.add_argument("--clear-owned", action="store_true")
    parser.add_argument("--prewarm-static", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    root = resolve_project_root()
    cfg = ConfigurationManager(project_root=root).load().config
    budget = ResourceBudgetManager(cfg.performance, target_dir=root)
    svc = SpeechSynthesisService(config=cfg, project_root=root, budget_manager=budget)
    try:
        actions: dict[str, object] = {}
        if args.clear_owned:
            actions["cleared"] = svc.cache.clear_owned_cache()
        if args.prewarm_static:
            cfg_pre = ConfigurationManager(project_root=root).load(
                runtime_overrides={"voice": {"tts": {"enabled": True}}}
            ).config
            svc_pre = SpeechSynthesisService(config=cfg_pre, project_root=root, budget_manager=budget)
            try:
                actions["prewarmed"] = svc_pre.cache.prewarm_phrases(
                    phrases=list(STATIC_PHRASE_ALLOWLIST)[:4],
                    synthesizer=lambda txt, lang, vid, spd: svc_pre.synthesize_and_maybe_play(
                        SpeechRequest(request_id="prewarm", text=txt, requested_language=lang, voice_id=vid, speed=spd, playback_requested=False)
                    ).waveform,
                    provider_id="kokoro_onnx",
                    model_digest=svc_pre._scheduler._model_digest_fn(),
                    voice_id="bm_george",
                    language="en-gb",
                    speed=1.0,
                )
            finally:
                svc_pre.shutdown()

        verify_report = None
        if args.verify:
            valid_c, corrupt_c = svc.cache.verify_disk_entries()
            verify_report = {"valid": valid_c, "corrupt_removed": corrupt_c}
        stats = svc.cache.stats().to_dict()
        payload = {
            "status": {
                "memory_enabled": cfg.voice.tts.cache.memory_enabled,
                "disk_enabled": cfg.voice.tts.cache.disk_enabled,
                "static_phrases_only": cfg.voice.tts.cache.static_phrases_only,
                "cache_private_content": cfg.voice.tts.cache.cache_private_content,
                "prewarm_on_startup": cfg.voice.tts.cache.prewarm_on_startup,
                "allowlist_count": len(STATIC_PHRASE_ALLOWLIST),
            },
            "statistics": stats,
            "verify": verify_report,
            "actions": actions,
        }
        if args.json:
            print(json.dumps(payload, indent=2))
            return 0

        print("JARVIS Lite — Bounded Speech Cache Diagnostics (Part 7.4)")
        print(f"Cache Policy   : memory_enabled={cfg.voice.tts.cache.memory_enabled} | disk_enabled={cfg.voice.tts.cache.disk_enabled} | static_only={cfg.voice.tts.cache.static_phrases_only}")
        print(f"Statistics     : {stats}")
        if verify_report is not None:
            print(f"Disk Verify    : {verify_report}")
        if actions:
            print(f"Actions        : {actions}")
        return 0
    finally:
        svc.shutdown()


if __name__ == "__main__":
    sys.exit(main())
