"""Controlled Part 6.4 end-to-end voice command smoke test (transcript preview or explicit confirmed Notepad launch)."""

from __future__ import annotations

import argparse
import dataclasses
import json
import sys
import wave
from pathlib import Path
from typing import Sequence

from jarvis_lite.core.application import JarvisApplication
from jarvis_lite.core.resource_budget import ResourceBudgetManager
from jarvis_lite.voice.capture import VoiceCaptureManager
from jarvis_lite.voice.models import AudioFormat
from jarvis_lite.voice.stt import SpeechRecognitionService
from jarvis_lite.voice.voice_router import VoiceCommandBridge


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
    parser = argparse.ArgumentParser(description="Controlled Part 6.4 voice command routing & execution smoke test.")
    parser.add_argument("--text", default=None, help="Synthetic raw transcript string to test cleanly without mic/Whisper.")
    parser.add_argument("--fixture", default=None, help="16 kHz mono WAV fixture to transcribe with real Whisper.")
    parser.add_argument("--real-model", action="store_true", help="Enable real whisper-cli.exe inference on WAV or capture.")
    parser.add_argument("--real-device", action="store_true", help="Use real Push-to-Talk microphone capture.")
    parser.add_argument("--seconds", type=float, default=3.0, help="Bounded capture seconds when --real-device is used.")
    parser.add_argument("--language", default="auto", help="STT language (auto | en | hi).")
    parser.add_argument("--mode", default="original", choices=("original", "roman_hindi", "bilingual"))
    parser.add_argument("--confirm-execute", action="store_true", help="Explicitly confirm reviewed non-destructive proposal via TRUSTED_TYPED_CONFIRM.")
    parser.add_argument("--json", action="store_true", help="Emit structured JSON output.")
    args = parser.parse_args(argv)

    overrides = None
    if args.confirm_execute:
        overrides = {
            "voice": {
                "routing": {"enabled": True, "execution_mode": "review_and_confirm"},
                "stt": {"enabled": True, "privacy": {"allow_temporary_wav": True}},
            }
        }
    elif args.real_model:
        overrides = {
            "voice": {
                "routing": {"enabled": True, "execution_mode": "preview_only"},
                "stt": {"enabled": True, "privacy": {"allow_temporary_wav": True}},
            }
        }

    app = JarvisApplication(project_root=Path("."))
    snap = app.initialize(runtime_overrides=overrides)
    try:
        cfg = snap.config
        bridge = VoiceCommandBridge(command_service=app.command_service, config=cfg)

        if args.real_device or args.fixture:
            budget = ResourceBudgetManager(cfg.performance, target_dir=Path("."))
            eff_stt = dataclasses.replace(
                cfg.voice.stt,
                enabled=True,
                privacy=dataclasses.replace(cfg.voice.stt.privacy, allow_temporary_wav=True),
            )
            eff_cfg = dataclasses.replace(cfg, voice=dataclasses.replace(cfg.voice, stt=eff_stt))
            stt_svc = SpeechRecognitionService(config=eff_cfg, project_root=Path("."), budget_manager=budget)
            try:
                if args.real_device:
                    cap_cfg = dataclasses.replace(
                        eff_cfg,
                        voice=dataclasses.replace(
                            eff_cfg.voice,
                            capture=dataclasses.replace(eff_cfg.voice.capture, enabled=True),
                        ),
                    )
                    cap_mgr = VoiceCaptureManager(config=cap_cfg, project_root=Path("."), budget_manager=budget)
                    secs = max(0.5, min(5.0, float(args.seconds)))
                    if not args.json:
                        print(f"Speak now ({secs:.1f}s bounded Push-to-Talk)...")
                    cap = cap_mgr.capture_for_duration(seconds=secs, trigger_mode="push_to_talk", export_wav=False)
                    tr = stt_svc.transcribe_capture(cap, language=args.language)
                    cap_mgr.discard_last_recording()
                else:
                    pcm, fmt = _read_wav(Path(args.fixture).resolve())
                    tr = stt_svc.transcribe_pcm(pcm_bytes=pcm, audio_format=fmt, language=args.language)
                res = bridge.process_transcript_result(tr, display_mode=args.mode)
            finally:
                stt_svc.shutdown()
        else:
            raw_txt = args.text or "Open Notepad"
            res = bridge.process_raw_transcript_text(raw_txt, language_hint=args.language, display_mode=args.mode)

        exec_res = None
        if args.confirm_execute and res.confirmation_id and res.status.value == "CONFIRMATION_REQUIRED":
            # Safety guard: smoke test only auto-confirms safe disposable test targets when explicitly requested
            allowed_smoke_tools = {"apps.open", "audio.get_volume", "windows.list", "windows.minimize"}
            tool_id = res.proposal.tool_id if res.proposal else None
            if tool_id in allowed_smoke_tools:
                exec_res = bridge.confirm_and_execute(
                    res,
                    confirmation_id=res.confirmation_id,
                    channel="TRUSTED_TYPED_CONFIRM",
                )

        out = {
            "preview_result": res.to_safe_dict(include_transcript_text=True),
            "executed_result": exec_res.to_safe_dict(include_transcript_text=True) if exec_res else None,
        }
        if args.json:
            print(json.dumps(out, indent=2, ensure_ascii=False))
        else:
            print(f"Preview : {res.status.value} | tool={getattr(res.proposal, 'tool_id', None)} | args={getattr(res.proposal, 'arguments', None)}")
            if exec_res:
                print(f"Executed: {exec_res.status.value} | msg={exec_res.message}")
        return 0
    except Exception as exc:  # noqa: BLE001
        if args.json:
            print(json.dumps({"error": str(exc)}, indent=2))
        else:
            print(f"[ERROR] {exc}", file=sys.stderr)
        return 1
    finally:
        app.shutdown()


if __name__ == "__main__":
    raise SystemExit(main())
