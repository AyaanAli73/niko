"""Inspect Part 7.4 asynchronous speech queue status, limits, and scheduling policies (read-only)."""

from __future__ import annotations

import argparse
import json
import sys

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.config.paths import resolve_project_root
from jarvis_lite.core.resource_budget import ResourceBudgetManager
from jarvis_lite.voice.tts import SpeechSynthesisService


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Inspect Phase 07 Part 7.4 speech queue diagnostics (read-only).")
    parser.add_argument("--status", action="store_true")
    parser.add_argument("--limits", action="store_true")
    parser.add_argument("--policies", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    root = resolve_project_root()
    cfg = ConfigurationManager(project_root=root).load().config
    budget = ResourceBudgetManager(cfg.performance, target_dir=root)
    svc = SpeechSynthesisService(config=cfg, project_root=root, budget_manager=budget)
    try:
        q_cfg = cfg.voice.tts.queue
        i_cfg = cfg.voice.tts.interruption
        c_cfg = cfg.voice.audio_coordination
        payload = {
            "status": svc.scheduler.get_status(),
            "limits": {
                "enabled": q_cfg.enabled,
                "asynchronous": q_cfg.asynchronous,
                "maximum_pending_jobs": q_cfg.maximum_pending_jobs,
                "maximum_ready_chunks": q_cfg.maximum_ready_chunks,
                "maximum_ready_audio_bytes": q_cfg.maximum_ready_audio_bytes,
                "prefetch_chunks": q_cfg.prefetch_chunks,
                "preferred_chunk_characters": q_cfg.preferred_chunk_characters,
                "maximum_chunk_characters": q_cfg.maximum_chunk_characters,
                "maximum_chunks_per_job": q_cfg.maximum_chunks_per_job,
            },
            "policies": {
                "coordination_mode": c_cfg.mode,
                "suspend_recognition_during_playback": c_cfg.suspend_recognition_during_playback,
                "suspend_wakeword_during_playback": c_cfg.suspend_wakeword_during_playback,
                "post_playback_cooldown_ms": c_cfg.post_playback_cooldown_ms,
                "require_verified_playback_stop": c_cfg.require_verified_playback_stop,
                "resume_only_previous_authorized_mode": c_cfg.resume_only_previous_authorized_mode,
                "push_to_talk_interrupts_speech": i_cfg.push_to_talk_interrupts_speech,
                "cancel_pending_on_stop": i_cfg.cancel_pending_on_stop,
                "discard_late_synthesis": i_cfg.discard_late_synthesis,
                "allow_spoken_barge_in": i_cfg.allow_spoken_barge_in,
                "stop_acknowledgement_audio": i_cfg.stop_acknowledgement_audio,
                "allow_priority_preemption": q_cfg.allow_priority_preemption,
            },
        }
        if args.json:
            print(json.dumps(payload, indent=2))
            return 0

        print("JARVIS Lite — Asynchronous Speech Queue Diagnostics (Part 7.4)")
        print(f"Scheduler      : enabled={q_cfg.enabled} | async={q_cfg.asynchronous} | mode={c_cfg.mode} | gen={payload['status']['active_generation']}")
        if args.status or not (args.limits or args.policies):
            print(f"Queue Status   : {payload['status']}")
        if args.limits:
            print(f"Queue Limits   : {payload['limits']}")
        if args.policies:
            print(f"Policies       : {payload['policies']}")
        return 0
    finally:
        svc.shutdown()


if __name__ == "__main__":
    sys.exit(main())
