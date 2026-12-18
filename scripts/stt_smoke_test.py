"""Controlled offline speech recognition smoke test (fixture PCM/WAV or real Push-to-Talk)."""

from __future__ import annotations

import argparse
import dataclasses
import json
import math
import struct
import sys
import wave
from pathlib import Path
from typing import Sequence

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.core.resource_budget import ResourceBudgetManager
from jarvis_lite.voice.capture import VoiceCaptureManager
from jarvis_lite.voice.models import TARGET_CAPTURE_FORMAT, AudioFormat
from jarvis_lite.voice.stt import (
    FakeSpeechRecognitionProvider,
    SpeechRecognitionService,
)


def _synth_pcm(seconds: float = 1.2, freq_hz: float = 440.0, amp: int = 2000) -> bytes:
    n = int(round(seconds * 16000))
    return struct.pack(
        f"<{n}h",
        *(int(amp * math.sin(2.0 * math.pi * freq_hz * i / 16000.0)) for i in range(n)),
    )


def _read_wav(wav_path: Path) -> tuple[bytes, AudioFormat]:
    with wave.open(str(wav_path), "rb") as w:
        fmt = AudioFormat(
            sample_rate=w.getframerate(),
            channels=w.getnchannels(),
            sample_width_bytes=w.getsampwidth(),
        )
        pcm = w.readframes(w.getnframes())
    return pcm, fmt


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Controlled offline speech recognition smoke test (preview-only).")
    parser.add_argument("--fixture", default=None, help="Path to 16 kHz mono WAV fixture to transcribe.")
    parser.add_argument("--real-model", action="store_true", help="Run genuine whisper-cli.exe + ggml-tiny.bin.")
    parser.add_argument("--real-device", action="store_true", help="Record bounded live Push-to-Talk microphone input.")
    parser.add_argument("--push-to-talk", action="store_true", help="Use Push-to-Talk capture mode with --real-device.")
    parser.add_argument("--seconds", type=float, default=3.0, help="Bounded capture seconds for --real-device (max 5s).")
    parser.add_argument("--language", default="auto", help="Recognition language: auto | en | hi.")
    parser.add_argument("--preview-only", action="store_true", default=True, help="Never execute recognized text.")
    parser.add_argument("--allow-temp-wav", action="store_true", help="Permit per-request cleaned temp WAV for smoke test.")
    parser.add_argument("--json", action="store_true", help="Emit JSON result.")
    args = parser.parse_args(argv)

    mgr = ConfigurationManager()
    snap = mgr.load()
    cfg = snap.config
    root = mgr.get_paths().project_root
    budget = ResourceBudgetManager(cfg.performance, target_dir=root)

    # Allow temporary WAV only when caller passed --allow-temp-wav OR config explicitly allows it
    effective_stt = cfg.voice.stt
    if args.real_model and not effective_stt.enabled:
        effective_stt = dataclasses.replace(effective_stt, enabled=True)
    if args.allow_temp_wav and not effective_stt.privacy.allow_temporary_wav:
        effective_stt = dataclasses.replace(
            effective_stt,
            privacy=dataclasses.replace(effective_stt.privacy, allow_temporary_wav=True),
        )
    effective_cfg = dataclasses.replace(cfg, voice=dataclasses.replace(cfg.voice, stt=effective_stt))

    provider = None
    mode = "real_model" if args.real_model else "synthetic_fake"
    if not args.real_model:
        effective_cfg = dataclasses.replace(
            effective_cfg,
            voice=dataclasses.replace(
                effective_cfg.voice,
                stt=dataclasses.replace(
                    effective_cfg.voice.stt,
                    enabled=True,
                    privacy=dataclasses.replace(effective_cfg.voice.stt.privacy, allow_temporary_wav=True),
                ),
            ),
        )
        provider = FakeSpeechRecognitionProvider(
            config=effective_cfg,
            raw_text="smoke test preview",
            detected_language="en" if args.language == "auto" else args.language,
        )

    stt_svc = SpeechRecognitionService(
        config=effective_cfg,
        project_root=root,
        budget_manager=budget,
        provider=provider,
    )

    try:
        if args.real_device:
            cap_cfg = dataclasses.replace(
                effective_cfg,
                voice=dataclasses.replace(
                    effective_cfg.voice,
                    capture=dataclasses.replace(effective_cfg.voice.capture, enabled=True),
                ),
            )
            cap_mgr = VoiceCaptureManager(config=cap_cfg, project_root=root, budget_manager=budget)
            secs = max(0.5, min(5.0, float(args.seconds)))
            if not args.json:
                print(f"Speak now for {secs:.1f}s (Push-to-Talk={args.push_to_talk}, preview-only)...")
            cap = cap_mgr.capture_for_duration(
                seconds=secs,
                trigger_mode="push_to_talk" if args.push_to_talk else "explicit_test",
                export_wav=False,
            )
            res = stt_svc.transcribe_capture(cap, language=args.language)
            cap_mgr.discard_last_recording()
        elif args.fixture:
            pcm, fmt = _read_wav(Path(args.fixture).resolve())
            res = stt_svc.transcribe_pcm(pcm_bytes=pcm, audio_format=fmt, language=args.language)
        else:
            res = stt_svc.transcribe_pcm(
                pcm_bytes=_synth_pcm(1.2),
                audio_format=TARGET_CAPTURE_FORMAT,
                language=args.language,
            )

        out = {
            "mode": mode,
            "preview_only": True,
            "result": res.to_safe_dict(include_transcript_text=True),
        }
        if args.json:
            print(json.dumps(out, indent=2, ensure_ascii=False))
        else:
            print(
                f"[{mode}] status={res.status.value} lang={res.detected_language} "
                f"dur={res.transcription_duration_ms:.0f}ms cleanup={res.cleanup_status} "
                f"raw_text={res.raw_text!r}"
            )
        return 0 if (res.complete or (mode == "real_model" and res.status.value in {"NO_SPEECH", "EMPTY_TRANSCRIPT", "AUDIO_REJECTED"} and not res.error_code)) else (0 if res.complete else 1)
    except Exception as exc:  # noqa: BLE001
        if args.json:
            print(json.dumps({"mode": mode, "error": str(exc)}, indent=2))
        else:
            print(f"[ERROR] {exc}", file=sys.stderr)
        return 1
    finally:
        stt_svc.shutdown()


if __name__ == "__main__":
    raise SystemExit(main())
