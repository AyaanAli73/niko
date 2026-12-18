"""Synthetic scenario response preview CLI (never executes real desktop actions)."""

from __future__ import annotations

import argparse
import json
import sys

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.config.paths import resolve_project_root
from jarvis_lite.responses import ResponseContext, ResponseService
from jarvis_lite.tools.contracts import ActionOutcome, ActionResult, ActionResultStatus


def _synthetic_result(scenario: str) -> ActionResult:
    sc = scenario.strip().lower()
    if sc == "verified-open":
        return ActionResult(
            request_id="syn_open_1",
            tool_id="apps.open",
            status=ActionResultStatus.OK,
            outcome=ActionOutcome.VERIFIED,
            safe_message="Google Chrome opened.",
            observed_state={"alias": "Chrome", "display_name": "Google Chrome"},
        )
    if sc == "partial-success":
        return ActionResult(
            request_id="syn_part_1",
            tool_id="workflows.run",
            status=ActionResultStatus.OK,
            outcome=ActionOutcome.PARTIALLY_EXECUTED,
            safe_message="3 of 5 files processed.",
            observed_state={"completed_count": 3, "total_count": 5},
        )
    if sc == "unverified":
        return ActionResult(
            request_id="syn_unver_1",
            tool_id="browser.play_result",
            status=ActionResultStatus.OK,
            outcome=ActionOutcome.UNVERIFIED,
            error_code="VIDEO_PAGE_OPENED_PLAYBACK_PENDING",
            safe_message="YouTube page opened; playback unverified.",
        )
    if sc == "failure":
        return ActionResult(
            request_id="syn_fail_1",
            tool_id="audio.set_volume",
            status=ActionResultStatus.FAILED,
            outcome=ActionOutcome.TIMEOUT,
            error_code="TIMEOUT",
            safe_message="Audio endpoint timed out.",
        )
    raise ValueError(f"Unknown synthetic scenario '{scenario}'.")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Preview synthetic JARVIS responses across personalities & locales.")
    parser.add_argument(
        "--scenario",
        default="verified-open",
        choices=["verified-open", "partial-success", "unverified", "confirmation", "failure"],
    )
    parser.add_argument("--personality", default="classic_jarvis")
    parser.add_argument("--language", default="hinglish")
    parser.add_argument("--addressing", default="sir")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    root = resolve_project_root()
    cfg = ConfigurationManager(project_root=root).load().config
    svc = ResponseService(config=cfg, project_root=root)
    ctx = ResponseContext(
        request_id="syn_preview",
        preferred_language=args.language,
        personality_id=args.personality,
        addressing_style=args.addressing,
    )

    if args.scenario == "confirmation":
        class _FakePending:
            confirmation_prompt = "Report.txt ko Final Report.txt rename kar doon?"
            expires_at = "2099-01-01T00:00:00+00:00"
        msg = svc.render_confirmation(_FakePending(), context=ctx)
    else:
        msg = svc.render_from_action_result(_synthetic_result(args.scenario), context=ctx)

    payload = {"synthetic_fixture": True, **msg.to_safe_dict()}
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(f"[SYNTHETIC PREVIEW] ({msg.personality_id}/{msg.language}/{msg.response_kind.value})")
        print(f"Display: {msg.display_text}")
        print(f"Speech : {msg.speech_text}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
