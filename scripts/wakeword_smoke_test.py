"""Synthetic or optional fixture smoke test for WakeActivationController (no mic auto-open)."""

from __future__ import annotations

import argparse
import json
import sys

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.config.paths import resolve_project_root
from jarvis_lite.core.resource_budget import ResourceBudgetManager
from jarvis_lite.voice.wakeword import (
    WAKE_FRAME_BYTES,
    FakeWakeWordProvider,
    OpenWakeWordProvider,
    WakeActivationController,
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Smoke-test Hey Jarvis wake lifecycle & cooldown safeguards.")
    parser.add_argument("--real-model", action="store_true", help="Attempt real OpenWakeWord ONNX provider if installed.")
    parser.add_argument("--json", action="store_true", help="Emit JSON output.")
    args = parser.parse_args(argv)

    root = resolve_project_root()
    cfg = ConfigurationManager(project_root=root).load().config
    budget = ResourceBudgetManager(cfg.performance, target_dir=root)

    if args.real_model:
        provider = OpenWakeWordProvider(config=cfg.voice.wakeword, project_root=root)
        ctrl = WakeActivationController(config=cfg, budget_manager=budget, provider=provider)
        state = ctrl.enable_wake_listening(explicit_user_action=True, qualified=True)
        status = ctrl.get_status()
        ctrl.disable_wake_listening()
        out = {"mode": "real_model", "initial_arm_state": state.value, "status": status}
        print(json.dumps(out, indent=2) if args.json else f"Real wake test: {out}")
        return 0 if state.value == "ARMED" else 1

    # Deterministic synthetic sequence: noise -> 2 consecutive high scores -> command -> disable
    fake = FakeWakeWordProvider(scores=[0.1, 0.2, 0.82, 0.91, 0.85, 0.05])
    ctrl = WakeActivationController(config=cfg, budget_manager=budget, provider=fake)
    st0 = ctrl.enable_wake_listening(explicit_user_action=True, qualified=True)
    frame = b"\x01\x00" * (WAKE_FRAME_BYTES // 2)
    detected_gen = None
    for i in range(6):
        res = ctrl.feed_audio_chunk(frame, now_monotonic=100.0 + i * 0.08)
        if res is not None and res.accepted:
            detected_gen = res.request_generation
            break
    cmd_out = ctrl.capture_command_after_wake(
        expected_generation=detected_gen or 0,
        trailing_command_chunks=[frame],
        has_speech_after_wake=True,
    )
    post_cycle = ctrl.finalize_command_cycle()
    disabled_state = ctrl.disable_wake_listening()

    payload = {
        "mode": "synthetic",
        "armed_state": st0.value,
        "wake_generation": detected_gen,
        "capture_accepted": cmd_out.accepted,
        "post_cycle_state": post_cycle.value,
        "disabled_state": disabled_state.value,
        "mic_active_after_disable": ctrl.mic_stream_active,
        "direct_execution": False,
    }
    print(json.dumps(payload, indent=2) if args.json else f"Wake smoke PASS: {payload}")
    return 0 if (detected_gen and cmd_out.accepted and not ctrl.mic_stream_active) else 1


if __name__ == "__main__":
    sys.exit(main())
