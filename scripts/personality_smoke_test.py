"""Controlled personality-to-speech smoke test reusing Part 7.1/7.2 TTS pipeline."""

from __future__ import annotations

import argparse
import json
import sys

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.config.paths import resolve_project_root
from jarvis_lite.core.resource_budget import ResourceBudgetManager
from jarvis_lite.responses import ResponseContext, ResponseService
from jarvis_lite.tools.contracts import ActionOutcome, ActionResult, ActionResultStatus
from jarvis_lite.voice.tts import SpeechSynthesisService


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Smoke-test personality response -> normalizer -> Kokoro/SAPI.")
    parser.add_argument("--personality", default="classic_jarvis")
    parser.add_argument("--language", default="hinglish")
    parser.add_argument("--provider", default="")
    parser.add_argument("--play", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    root = resolve_project_root()
    overrides: dict[str, object] = {"voice": {"tts": {"enabled": True}}}
    if args.provider:
        overrides = {"voice": {"tts": {"enabled": True, "provider": args.provider}}}
    cfg = ConfigurationManager(project_root=root).load(runtime_overrides=overrides).config
    resp_svc = ResponseService(config=cfg, project_root=root)
    budget = ResourceBudgetManager(cfg.performance, target_dir=root)
    tts_svc = SpeechSynthesisService(config=cfg, project_root=root, budget_manager=budget)
    try:
        ctx = ResponseContext(
            request_id="smoke_pers_1",
            preferred_language=args.language,
            personality_id=args.personality,
            addressing_style="sir",
            speech_enabled=True,
        )
        msg = resp_svc.render_from_action_result(
            ActionResult(
                request_id="smoke_pers_1",
                tool_id="apps.open",
                status=ActionResultStatus.OK,
                outcome=ActionOutcome.VERIFIED,
                safe_message="Google Chrome opened.",
                observed_state={"alias": "Chrome", "display_name": "Chrome"},
            ),
            context=ctx,
            deterministic_variant=0,
        )
        s_res = resp_svc.speak_response(msg, tts_service=tts_svc, play=bool(args.play))
        payload = {"response": msg.to_safe_dict(), "synthesis": s_res.to_safe_dict()}
        if args.json:
            print(json.dumps(payload, ensure_ascii=False, indent=2))
        else:
            print(f"Display: {msg.display_text}")
            print(f"TTS    : status={s_res.status.value} | provider={s_res.provider_id} | audio_ms={s_res.audio_duration_ms:.1f}")
        return 0 if s_res.status.value in {"SYNTHESIZED", "PLAYBACK_COMPLETED"} else 1
    finally:
        tts_svc.shutdown()


if __name__ == "__main__":
    sys.exit(main())
