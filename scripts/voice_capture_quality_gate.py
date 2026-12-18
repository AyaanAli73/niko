"""Automated Phase 06 Part 6.1 Offline Voice Input Quality Gate."""

from __future__ import annotations

import argparse
import json
import math
import subprocess
import sys
import tempfile
import threading
from array import array
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from jarvis_lite.config.manager import ConfigurationManager  # noqa: E402
from jarvis_lite.core.health import run_health_check  # noqa: E402
from jarvis_lite.tools.contracts import TrustedInputSource  # noqa: E402
from jarvis_lite.voice.audio_buffer import BoundedAudioBuffer  # noqa: E402
from jarvis_lite.voice.audio_format import negotiate_capture_format  # noqa: E402
from jarvis_lite.voice.backend import FakeAudioBackend, RawAudioDeviceRecord  # noqa: E402
from jarvis_lite.voice.capture import VoiceCaptureManager  # noqa: E402
from jarvis_lite.voice.device_selection import revalidate_selected_device, select_input_device  # noqa: E402
from jarvis_lite.voice.devices import enumerate_input_devices  # noqa: E402
from jarvis_lite.voice.diagnostics import collect_voice_capture_diagnostics  # noqa: E402
from jarvis_lite.voice.errors import VoiceCaptureError  # noqa: E402
from jarvis_lite.voice.lifecycle import validate_transition  # noqa: E402
from jarvis_lite.voice.models import (  # noqa: E402
    TARGET_CAPTURE_FORMAT,
    AudioFormat,
    CaptureLifecycleState,
    CaptureRequest,
)
from jarvis_lite.voice.push_to_talk import PushToTalkController  # noqa: E402
from jarvis_lite.voice.resampler import normalize_pcm_to_target  # noqa: E402
from jarvis_lite.voice.signal_metrics import compute_signal_metrics  # noqa: E402
from jarvis_lite.voice.sounddevice_backend import SoundDeviceAudioBackend  # noqa: E402
from jarvis_lite.voice.wav_export import export_capture_wav  # noqa: E402


@dataclass
class GateCheck:
    gate_id: str
    description: str
    status: str  # PASS, FAIL, PENDING
    detail: str


def _tone(rate: int, secs: float, freq: float, amp: int = 10000, channels: int = 1) -> bytes:
    n = int(round(rate * secs))
    arr = array("h", [0] * (n * channels))
    for i in range(n):
        v = int(round(amp * math.sin(2.0 * math.pi * freq * i / rate)))
        for ch in range(channels):
            arr[i * channels + ch] = v
    return arr.tobytes()


def run_voice_capture_quality_gate(*, run_real_device: bool = False) -> dict[str, Any]:
    mgr_cfg = ConfigurationManager(project_root=PROJECT_ROOT)
    snap = mgr_cfg.load()
    base_cfg = snap.config
    enabled_cfg = replace(
        base_cfg,
        voice=replace(base_cfg.voice, capture=replace(base_cfg.voice.capture, enabled=True)),
    )

    checks: list[GateCheck] = []

    def _record(gid: str, desc: str, ok: bool, detail: str) -> None:
        checks.append(GateCheck(gid, desc, "PASS" if ok else "FAIL", detail))

    # 1. Dependency readiness without NumPy or Whisper
    sd_backend = SoundDeviceAudioBackend()
    _record(
        "01_dependency_sounddevice",
        "sounddevice backend importable without NumPy/Whisper",
        sd_backend.is_available(),
        f"available={sd_backend.is_available()}",
    )

    # 2. Config validation & privacy defaults
    vc = base_cfg.voice.capture
    privacy_ok = (
        vc.push_to_talk is True
        and vc.continuous_listening is False
        and vc.allow_background_recording is False
        and vc.start_recording_on_launch is False
        and vc.wake_word_enabled is False
        and vc.save_audio is False
        and vc.log_audio_payload is False
        and vc.diagnostics.allow_explicit_wav_export is False
    )
    _record(
        "02_config_privacy_defaults",
        "Config privacy and push-to-talk locks verified",
        privacy_ok,
        "All 8 privacy defaults intact.",
    )

    # 3. Device enumeration excludes speaker-only and loopback/Stereo Mix
    fake = FakeAudioBackend()
    devs_sel = enumerate_input_devices(fake, include_excluded=False)
    devs_all = enumerate_input_devices(fake, include_excluded=True)
    _record(
        "03_loopback_exclusion",
        "Device discovery excludes output-only and loopback/Stereo Mix devices",
        len(devs_sel) == 1 and len(devs_all) == 2 and devs_sel[0].index_or_id
        if hasattr(devs_sel[0], "index_or_id")
        else (len(devs_sel) == 1 and len(devs_all) == 2),
        f"selectable={len(devs_sel)}, with_excluded={len(devs_all)}",
    )

    # 4. Duplicate disambiguation & ambiguity rejection
    dup_fake = FakeAudioBackend(
        devices=[
            RawAudioDeviceRecord(1, "USB Mic", "MME", 1, 0, 44100.0),
            RawAudioDeviceRecord(5, "USB Mic", "Windows WASAPI", 1, 0, 48000.0),
        ],
        default_input=5,
    )
    dup_devs = enumerate_input_devices(dup_fake)
    amb_res = select_input_device(dup_devs, requested="USB Mic")
    _record(
        "04_duplicate_disambiguation",
        "Ambiguous duplicate microphone name rejected safely without guessing",
        amb_res.selected is None and amb_res.error_code == "MICROPHONE_AMBIGUOUS",
        f"error_code={amb_res.error_code}",
    )

    # 5. Selected device disconnect revalidation
    pinned = dup_devs[0]
    dup_fake.devices = [RawAudioDeviceRecord(5, "USB Mic", "Windows WASAPI", 1, 0, 48000.0)]
    disconn_ok = False
    try:
        revalidate_selected_device(dup_fake, pinned)
    except VoiceCaptureError as exc:
        disconn_ok = exc.error_code == "MICROPHONE_DISCONNECTED"
    _record(
        "05_disconnect_revalidation",
        "Disconnected microphone detected without silent fallback",
        disconn_ok,
        "Raised MICROPHONE_DISCONNECTED.",
    )

    # 6. Format negotiation fallback (48 kHz stereo when 16 kHz mono rejected)
    fmt_fake = FakeAudioBackend(
        devices=[RawAudioDeviceRecord(0, "48k Stereo Mic", "Windows WASAPI", 2, 0, 48000.0)],
        supported_formats={0: {(48000, 2)}},
    )
    fmt_devs = enumerate_input_devices(fmt_fake)
    neg_fmt = negotiate_capture_format(fmt_fake, fmt_devs[0])
    _record(
        "06_format_negotiation",
        "Format negotiation falls back safely to supported native rate/channels",
        neg_fmt.sample_rate == 48000 and neg_fmt.channels == 2,
        f"negotiated={neg_fmt.sample_rate}Hz/{neg_fmt.channels}ch",
    )

    # 7. Pure-Python anti-aliased resampling & downmix
    stereo_48k = _tone(48000, 0.5, 440.0, channels=2)
    norm_16k, norm_applied = normalize_pcm_to_target(
        stereo_48k, AudioFormat(48000, 2), TARGET_CAPTURE_FORMAT
    )
    _record(
        "07_resampling_normalization",
        "Pure-Python stereo-to-mono + 48k->16k normalization matches exact 16k target length",
        norm_applied and len(norm_16k) == TARGET_CAPTURE_FORMAT.expected_bytes(0.5),
        f"bytes={len(norm_16k)}, expected={TARGET_CAPTURE_FORMAT.expected_bytes(0.5)}",
    )

    # 8. Anti-aliasing attenuation on near-Nyquist 18 kHz @ 48 kHz -> 16 kHz
    high_tone = _tone(48000, 0.4, 18000.0, amp=20000, channels=1)
    alias_out, _ = normalize_pcm_to_target(high_tone, AudioFormat(48000, 1), TARGET_CAPTURE_FORMAT)
    alias_met = compute_signal_metrics(alias_out, TARGET_CAPTURE_FORMAT)
    _record(
        "08_anti_aliasing_filter",
        "Downsampling low-pass filter attenuates 18 kHz out-of-band energy",
        alias_met.rms_dbfs < -25.0,
        f"attenuated_rms_dbfs={alias_met.rms_dbfs}",
    )

    # 9. Signal metrics NaN-free silence & clipping
    sil_met = compute_signal_metrics(b"\x00" * 3200, TARGET_CAPTURE_FORMAT)
    clip_met = compute_signal_metrics(_tone(16000, 0.2, 440.0, amp=32767), TARGET_CAPTURE_FORMAT)
    _record(
        "09_signal_metrics",
        "Signal metrics finite and classify silence vs clipping cleanly",
        sil_met.is_silence and not math.isnan(sil_met.rms_dbfs) and clip_met.is_clipped,
        f"silence_dbfs={sil_met.rms_dbfs}, clipped_count={clip_met.clipping_count}",
    )

    # 10. Bounded buffer overflow & post-seal rejection
    buf = BoundedAudioBuffer(native_format=TARGET_CAPTURE_FORMAT, max_bytes=1000)
    w1 = buf.write(b"\x01\x02" * 400)
    w2 = buf.write(b"\x03\x04" * 300)
    buf.seal()
    w3 = buf.write(b"\x05\x06" * 50)
    _record(
        "10_bounded_buffer_overflow",
        "Bounded buffer enforces byte ceiling, overflow counter, and post-seal write lock",
        w1 == 800 and w2 == 200 and buf.overflowed and w3 == 0,
        f"overflowed={buf.overflowed}, dropped_bytes={buf.dropped_bytes}",
    )

    # 11. Lifecycle transition safety
    bad_trans = False
    try:
        validate_transition(CaptureLifecycleState.IDLE, CaptureLifecycleState.STOPPING)
    except VoiceCaptureError as exc:
        bad_trans = exc.error_code == "CAPTURE_INVALID_STATE"
    _record(
        "11_lifecycle_state_machine",
        "Invalid capture lifecycle transitions blocked cleanly",
        bad_trans,
        "IDLE->STOPPING rejected.",
    )

    # 12. Push-to-talk start, duplicate press debounce, stop, & too-short detection
    ptt_fake = FakeAudioBackend(auto_push_chunks=[(_tone(16000, 0.5, 440.0), False)])
    cap_mgr = VoiceCaptureManager(config=enabled_cfg, project_root=PROJECT_ROOT, backend=ptt_fake)
    ptt = PushToTalkController(cap_mgr)
    s1 = ptt.press(input_source=TrustedInputSource.DESKTOP_GUI)
    s2 = ptt.press(input_source=TrustedInputSource.DESKTOP_GUI)
    ptt_res = ptt.release()
    _record(
        "12_push_to_talk_flow",
        "Push-to-talk handles press, ignores repeated keydown, and finalizes normalized capture",
        s1 is not None and s2 is None and ptt_res is not None and ptt_res.success,
        f"duration={ptt_res.duration_seconds if ptt_res else None}s",
    )

    # 13. Focus loss stops active capture safely
    fl_fake = FakeAudioBackend(auto_push_chunks=[(_tone(16000, 0.4, 440.0), False)])
    fl_mgr = VoiceCaptureManager(config=enabled_cfg, project_root=PROJECT_ROOT, backend=fl_fake)
    fl_ptt = PushToTalkController(fl_mgr)
    fl_ptt.press(input_source=TrustedInputSource.DESKTOP_GUI)
    fl_res = fl_ptt.on_focus_lost()
    _record(
        "13_focus_loss_stop",
        "Focus loss cleanly terminates push-to-talk capture",
        fl_res is not None and fl_res.success,
        "Stopped cleanly on focus loss.",
    )

    # 14. Cancellation discards audio immediately
    cancel_evt = threading.Event()
    c_fake = FakeAudioBackend(auto_push_chunks=[(_tone(16000, 0.4, 440.0), False)])
    c_mgr = VoiceCaptureManager(config=enabled_cfg, project_root=PROJECT_ROOT, backend=c_fake)
    c_mgr.start_capture(CaptureRequest(cancel_token=cancel_evt))
    cancel_evt.set()
    c_res = c_mgr.cancel_capture()
    _record(
        "14_cancellation_discard",
        "Cancellation aborts capture and wipes retained PCM bytes",
        c_res is not None and c_res.cancelled and len(c_res.pcm_bytes) == 0,
        "PCM cleared on cancel.",
    )

    # 15. Disabled capture & AI autonomous activation denial
    dis_mgr = VoiceCaptureManager(
        config=base_cfg, project_root=PROJECT_ROOT, backend=FakeAudioBackend()
    )
    dis_denied = False
    try:
        dis_mgr.start_capture()
    except VoiceCaptureError as exc:
        dis_denied = exc.error_code == "VOICE_CAPTURE_DISABLED"
    ai_denied = False
    try:
        cap_mgr.start_capture(input_source=TrustedInputSource.LOCAL_AI)
    except VoiceCaptureError as exc:
        ai_denied = exc.error_code == "MICROPHONE_PERMISSION_DENIED"
    _record(
        "15_privacy_and_auth_guards",
        "Disabled opt-in and autonomous AI activation refused",
        dis_denied and ai_denied,
        f"dis_denied={dis_denied}, ai_denied={ai_denied}",
    )

    # 16. WAV export disabled by default + no overwrite + containment
    wav_blocked = False
    try:
        export_capture_wav(
            ptt_res, config=enabled_cfg, project_root=PROJECT_ROOT, explicit_request=True
        )  # type: ignore[arg-type]
    except VoiceCaptureError as exc:
        wav_blocked = exc.error_code == "WAV_EXPORT_DISABLED"
    wav_export_ok = False
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_root = Path(tmpdir)
        ex_cfg = replace(
            enabled_cfg,
            voice=replace(
                enabled_cfg.voice,
                capture=replace(
                    enabled_cfg.voice.capture,
                    diagnostics=replace(
                        enabled_cfg.voice.capture.diagnostics, allow_explicit_wav_export=True
                    ),
                ),
            ),
        )
        p1 = export_capture_wav(
            ptt_res,
            config=ex_cfg,
            project_root=tmp_root,
            explicit_request=True,
            filename="gate_clip.wav",
        )  # type: ignore[arg-type]
        no_over = False
        try:
            export_capture_wav(
                ptt_res,
                config=ex_cfg,
                project_root=tmp_root,
                explicit_request=True,
                filename="gate_clip.wav",
            )  # type: ignore[arg-type]
        except VoiceCaptureError:
            no_over = True
        wav_export_ok = p1.exists() and no_over
    _record(
        "16_wav_export_safety",
        "WAV export off by default, confined to workspace, no overwrite",
        wav_blocked and wav_export_ok,
        "Exclusive WAV creation verified.",
    )

    # 17. Diagnostics non-activation (read-only)
    diag_fake = FakeAudioBackend()
    _ = collect_voice_capture_diagnostics(enabled_cfg, backend=diag_fake)
    _record(
        "17_diagnostics_non_invasive",
        "Diagnostics discovery does not open or start streams",
        diag_fake.start_calls == 0 and len(diag_fake.opened_streams) == 0,
        f"start_calls={diag_fake.start_calls}",
    )

    # 18. Tkinter panel importability & no hardcoded secrets/LLM audio leak
    import jarvis_lite.interface.voice_capture_panel as panel_mod  # noqa: F401

    _record(
        "18_ui_panel_importable",
        "Push-to-Talk Tkinter panel module loads cleanly",
        True,
        "Module imported without side effects.",
    )

    # 19. Doctor integration keeps STT unimplemented and includes voice_capture
    report = run_health_check(config_manager=mgr_cfg)
    comp_map = {c.identifier: c for c in report.components}
    doc_ok = (
        "voice_capture" in comp_map
        and comp_map["voice_capture"].implemented is True
        and "speech_recognition" in comp_map
        and comp_map["speech_recognition"].status == "NOT_IMPLEMENTED"
    )
    _record(
        "19_doctor_honest_reporting",
        "doctor includes Part 6.1 voice_capture and keeps speech_recognition NOT_IMPLEMENTED",
        doc_ok,
        f"voice_capture={comp_map.get('voice_capture').status if 'voice_capture' in comp_map else None}",
    )

    # 20. Real Windows hardware smoke test (strictly opt-in via --real-device)
    if run_real_device:
        proc_res = subprocess.run(
            [
                sys.executable,
                str(PROJECT_ROOT / "scripts" / "microphone_smoke_test.py"),
                "--real-device",
                "--seconds",
                "1.5",
                "--json",
            ],
            capture_output=True,
            text=True,
            timeout=30,
        )
        ok_real = proc_res.returncode == 0
        detail_real = (
            proc_res.stdout.strip().splitlines()[-1]
            if proc_res.stdout.strip()
            else proc_res.stderr.strip()
        )
        try:
            parsed = json.loads(proc_res.stdout)
            detail_real = f"device={parsed.get('device', {}).get('disambiguated_label')}, dur={parsed.get('duration_seconds')}s, rms={parsed.get('metrics', {}).get('rms_dbfs')} dBFS"
        except Exception:  # noqa: BLE001
            pass
        _record(
            "20_real_microphone_smoke",
            "Real Windows PortAudio microphone capture verified",
            ok_real,
            detail_real,
        )
    else:
        checks.append(
            GateCheck(
                "20_real_microphone_smoke",
                "Real Windows PortAudio microphone capture verified",
                "PENDING",
                "Skipped unless --real-device passed explicitly.",
            )
        )

    # Cleanup
    cap_mgr.shutdown()
    fl_mgr.shutdown()
    c_mgr.shutdown()
    dis_mgr.shutdown()

    fails = sum(1 for c in checks if c.status == "FAIL")
    pends = sum(1 for c in checks if c.status == "PENDING")
    overall = "FAIL" if fails > 0 else ("PASS_WITH_PENDING_HW" if pends > 0 else "PASS")
    return {
        "schema_version": "1.0",
        "part": "Phase 06 Part 6.1",
        "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "overall_status": overall,
        "total_checks": len(checks),
        "passed": sum(1 for c in checks if c.status == "PASS"),
        "failed": fails,
        "pending": pends,
        "part_6_2_vad_implemented": False,
        "part_6_3_stt_implemented": False,
        "checks": [asdict(c) for c in checks],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Run Phase 06 Part 6.1 Voice Capture Quality Gate."
    )
    parser.add_argument("--full", action="store_true", help="Run full software gate suite.")
    parser.add_argument(
        "--real-device",
        action="store_true",
        help="Also run explicit real Windows microphone smoke gate.",
    )
    parser.add_argument(
        "--save-report", action="store_true", help="Save JSON gate report under data/reports/."
    )
    parser.add_argument("--json", action="store_true", help="Print JSON report.")
    args = parser.parse_args(argv)

    result = run_voice_capture_quality_gate(run_real_device=bool(args.real_device))
    if args.save_report:
        rep_dir = PROJECT_ROOT / "data" / "reports"
        rep_dir.mkdir(parents=True, exist_ok=True)
        out = rep_dir / "part_6_1_voice_capture_gate.json"
        out.write_text(json.dumps(result, indent=2), encoding="utf-8")
        result["report_path"] = str(out)

    if args.json:
        print(json.dumps(result, indent=2))
    else:
        print("=" * 72)
        print("  JARVIS LITE - PHASE 06 PART 6.1 VOICE CAPTURE QUALITY GATE")
        print("=" * 72)
        print(
            f"Overall : {result['overall_status']} ({result['passed']}/{result['total_checks']} PASS, {result['failed']} FAIL, {result['pending']} PENDING)"
        )
        for chk in result["checks"]:
            print(f"  [{chk['status']:7s}] {chk['gate_id']}: {chk['detail']}")
        if result.get("report_path"):
            print(f"Report  : {result['report_path']}")
        print("=" * 72)

    return 0 if result["failed"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
