"""CLI smoke test for Part 6.2 VAD segmentation (synthetic, reviewed fixtures, or opt-in mic)."""

from __future__ import annotations

import argparse
import json
import sys
import wave
from dataclasses import replace
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from jarvis_lite.config.manager import ConfigurationManager  # noqa: E402
from jarvis_lite.tools.contracts import TrustedInputSource  # noqa: E402
from jarvis_lite.voice.models import TARGET_CAPTURE_FORMAT, AudioFormat  # noqa: E402
from jarvis_lite.voice.resampler import normalize_pcm_to_target  # noqa: E402
from jarvis_lite.voice.vad import StopReason, VadError, VoiceActivityService  # noqa: E402
from tests.fixtures.audio.fixture_builder import build_vad_scenario  # noqa: E402


def _resolve_reviewed_fixture_wav(fixture_arg: str) -> tuple[bytes, AudioFormat]:
    raw_path = Path(fixture_arg)
    if not raw_path.suffix:
        scen = build_vad_scenario(fixture_arg)
        return scen.pcm_bytes, TARGET_CAPTURE_FORMAT

    allowed_roots = (
        (PROJECT_ROOT / "tests" / "fixtures" / "audio").resolve(),
        (PROJECT_ROOT / "data" / "voice" / "recordings").resolve(),
    )
    resolved = (PROJECT_ROOT / raw_path).resolve() if not raw_path.is_absolute() else raw_path.resolve()
    if not any(str(resolved).startswith(str(root)) for root in allowed_roots):
        raise VadError(
            "VAD_FORMAT_UNSUPPORTED",
            "Fixture file path must reside under tests/fixtures/audio/ or data/voice/recordings/.",
        )
    if not resolved.exists() or resolved.is_symlink():
        raise VadError("VAD_FORMAT_UNSUPPORTED", f"Fixture file '{resolved.name}' missing or invalid.")
    with wave.open(str(resolved), "rb") as w:
        fmt = AudioFormat(
            sample_rate=w.getframerate(),
            channels=w.getnchannels(),
            sample_width_bytes=w.getsampwidth(),
        )
        pcm = w.readframes(w.getnframes())
    norm, _ = normalize_pcm_to_target(pcm, fmt, TARGET_CAPTURE_FORMAT)
    return norm, TARGET_CAPTURE_FORMAT


def run_vad_smoke(
    *,
    fixture_name: str | None,
    real_device: bool,
    device: str,
    seconds: float,
    auto_endpoint: bool,
) -> dict[str, Any]:
    cfg_mgr = ConfigurationManager(project_root=PROJECT_ROOT)
    snap = cfg_mgr.load()
    base_cfg = snap.config
    vad_svc = VoiceActivityService(base_cfg)

    if real_device:
        from jarvis_lite.voice.capture import VoiceCaptureManager

        eff_cfg = replace(
            base_cfg,
            voice=replace(
                base_cfg.voice,
                capture=replace(base_cfg.voice.capture, enabled=True),
                vad=replace(base_cfg.voice.vad, auto_endpoint_enabled=auto_endpoint),
            ),
        )
        cap = VoiceCaptureManager(config=eff_cfg, project_root=PROJECT_ROOT)
        try:
            res = cap.capture_for_duration(
                seconds=seconds,
                requested_device=device,
                trigger_mode="push_to_talk",
                export_wav=False,
                input_source=TrustedInputSource.CLI_ONESHOT,
            )
            payload = res.to_safe_dict()
            payload["mode"] = "real_device"
            return payload
        finally:
            cap.shutdown()

    target_fixture = fixture_name or "clean_utterance_with_preroll"
    pcm, fmt = _resolve_reviewed_fixture_wav(target_fixture)
    utt = vad_svc.analyze_pcm(pcm, audio_format=fmt, stop_reason=StopReason.PTT_RELEASED)
    out = utt.to_safe_dict()
    out["mode"] = "fixture" if fixture_name else "synthetic"
    out["fixture"] = target_fixture
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run JARVIS Lite Part 6.2 VAD smoke test.")
    parser.add_argument("--synthetic", action="store_true", help="Run default deterministic synthetic scenario.")
    parser.add_argument("--fixture", default=None, help="Named scenario or reviewed WAV under tests/fixtures/audio/ or data/voice/recordings/.")
    parser.add_argument("--real-device", action="store_true", help="Explicitly capture bounded audio from host microphone.")
    parser.add_argument("--push-to-talk", action="store_true", help="Simulate push-to-talk capture trigger.")
    parser.add_argument("--device", default="default", help="Target microphone when using --real-device.")
    parser.add_argument("--seconds", type=float, default=2.0, help="Bounded capture duration (default: 2.0s).")
    parser.add_argument("--auto-endpoint", action="store_true", help="Enable Mode B live endpointing where supported.")
    parser.add_argument("--json", action="store_true", help="Print JSON output.")
    args = parser.parse_args(argv)

    result = run_vad_smoke(
        fixture_name=args.fixture,
        real_device=bool(args.real_device),
        device=args.device,
        seconds=max(0.4, min(10.0, float(args.seconds))),
        auto_endpoint=bool(args.auto_endpoint),
    )
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        print("=" * 68)
        print(f"  JARVIS LITE - VAD SMOKE TEST ({str(result.get('mode', '')).upper()})")
        print("=" * 68)
        if result.get("utterance"):
            u = result["utterance"]
            print(f"Capture       : duration={result.get('duration_seconds')}s, stop={result.get('stop_reason')}")
            print(f"Utterance VAD : status={u.get('status')}, retained={u.get('retained_duration_ms')}ms, usable={u.get('usable_for_transcription')}")
        else:
            print(f"Fixture       : {result.get('fixture')} | status={result.get('status')}")
            print(
                f"Retained      : {result.get('retained_duration_ms')} / {result.get('original_duration_ms')} ms "
                f"(pre={result.get('pre_roll_retained_ms')}ms, post={result.get('post_roll_retained_ms')}ms)"
            )
            print(f"Usable        : {result.get('usable_for_transcription')} | Flags: {result.get('quality_flags')}")
        print("=" * 68)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
