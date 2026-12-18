"""Explicit user-triggered bounded microphone capture smoke test CLI."""

from __future__ import annotations

import argparse
import json
import math
import sys
from array import array
from dataclasses import replace
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from jarvis_lite.config.manager import ConfigurationManager  # noqa: E402
from jarvis_lite.core.resource_budget import ResourceBudgetManager  # noqa: E402
from jarvis_lite.tools.contracts import TrustedInputSource  # noqa: E402
from jarvis_lite.voice.backend import FakeAudioBackend  # noqa: E402
from jarvis_lite.voice.capture import VoiceCaptureManager  # noqa: E402


def _make_sine_pcm_bytes(
    sample_rate: int = 16000, duration_s: float = 0.6, freq_hz: float = 440.0, amp: int = 12000
) -> bytes:
    n = int(round(sample_rate * duration_s))
    arr = array(
        "h",
        (int(round(amp * math.sin(2.0 * math.pi * freq_hz * i / sample_rate))) for i in range(n)),
    )
    return arr.tobytes()


def run_smoke_test(
    *,
    real_device: bool,
    seconds: float,
    device_query: str | None,
    export_wav: bool,
) -> dict[str, Any]:
    """Run either a deterministic synthetic pipeline check or an explicit opt-in real mic capture."""
    mgr_cfg = ConfigurationManager(project_root=PROJECT_ROOT)
    snap = mgr_cfg.load()
    base_cfg = snap.config
    # In-memory explicit smoke authorization (does NOT mutate config.toml on disk).
    vcap = replace(
        base_cfg.voice.capture,
        enabled=True,
        diagnostics=replace(
            base_cfg.voice.capture.diagnostics, allow_explicit_wav_export=export_wav
        ),
    )
    eff_cfg = replace(base_cfg, voice=replace(base_cfg.voice, capture=vcap))
    budget = ResourceBudgetManager(eff_cfg.performance, target_dir=PROJECT_ROOT)

    if not real_device:
        fake = FakeAudioBackend(
            auto_push_chunks=[(_make_sine_pcm_bytes(duration_s=seconds), False)]
        )
        cap = VoiceCaptureManager(
            config=eff_cfg, project_root=PROJECT_ROOT, backend=fake, budget_manager=budget
        )
        try:
            cap.start_capture(input_source=TrustedInputSource.CLI_ONESHOT)
            res = cap.stop_capture()
            payload = res.to_safe_dict()
            payload["mode"] = "synthetic"
            return payload
        finally:
            cap.shutdown()

    cap = VoiceCaptureManager(config=eff_cfg, project_root=PROJECT_ROOT, budget_manager=budget)
    try:
        res = cap.capture_for_duration(
            seconds=seconds,
            requested_device=device_query,
            trigger_mode="test_mic",
            export_wav=export_wav,
            input_source=TrustedInputSource.CLI_ONESHOT,
        )
        payload = res.to_safe_dict()
        payload["mode"] = "real_device"
        return payload
    finally:
        cap.shutdown()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Run JARVIS Lite bounded microphone capture smoke test."
    )
    parser.add_argument(
        "--synthetic",
        action="store_true",
        help="Use deterministic in-memory FakeAudioBackend (default if --real-device omitted).",
    )
    parser.add_argument(
        "--real-device",
        action="store_true",
        help="Explicitly capture audio from physical Windows microphone.",
    )
    parser.add_argument(
        "--seconds", type=float, default=2.0, help="Capture duration in seconds (default: 2.0)."
    )
    parser.add_argument(
        "--device", default=None, help="Optional microphone index, ID, or unambiguous name."
    )
    parser.add_argument(
        "--export-wav",
        action="store_true",
        help="Save captured audio under data/voice/recordings/.",
    )
    parser.add_argument("--json", action="store_true", help="Emit JSON output.")
    args = parser.parse_args(argv)

    seconds = max(0.3, min(10.0, float(args.seconds)))
    payload = run_smoke_test(
        real_device=bool(args.real_device),
        seconds=seconds,
        device_query=args.device,
        export_wav=bool(args.export_wav),
    )

    if args.json:
        print(json.dumps(payload, indent=2))
        return 0 if payload.get("success") else 1

    print("=" * 64)
    print(f"  JARVIS LITE - MICROPHONE SMOKE TEST ({payload.get('mode', '').upper()})")
    print("=" * 64)
    print(f"Success    : {payload.get('success')} (state={payload.get('state')})")
    if payload.get("device"):
        print(f"Device     : {payload['device'].get('disambiguated_label')}")
    print(f"Duration   : {payload.get('duration_seconds')} s")
    print(f"Normalized : {payload.get('normalized_format')}")
    if payload.get("metrics"):
        m = payload["metrics"]
        print(
            f"RMS / Peak : {m.get('rms_dbfs')} dBFS / {m.get('peak_dbfs')} dBFS | silence={m.get('is_silence')} | clipped={m.get('is_clipped')}"
        )
    if payload.get("wav_path"):
        print(f"WAV Saved  : {payload['wav_path']}")
    print(f"Message    : {payload.get('message')}")
    print("=" * 64)
    return 0 if payload.get("success") else 1


if __name__ == "__main__":
    raise SystemExit(main())
