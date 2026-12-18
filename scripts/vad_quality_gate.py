"""Automated Phase 06 Part 6.2 Voice Activity Detection & Segmentation Quality Gate."""

from __future__ import annotations

import argparse
import json
import sys
import threading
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
from jarvis_lite.voice.activity.frame_splitter import FrameSplitter  # noqa: E402
from jarvis_lite.voice.activity.noise_estimator import AdaptiveNoiseEstimator  # noqa: E402
from jarvis_lite.voice.backend import FakeAudioBackend  # noqa: E402
from jarvis_lite.voice.capture import VoiceCaptureManager  # noqa: E402
from jarvis_lite.voice.models import AudioFormat  # noqa: E402
from jarvis_lite.voice.push_to_talk import PushToTalkController  # noqa: E402
from jarvis_lite.voice.vad import (  # noqa: E402
    DetectorState,
    LiveVadMonitor,
    StopReason,
    VadError,
    VoiceActivityService,
)
from tests.fixtures.audio.fixture_builder import (  # noqa: E402
    build_vad_scenario,
    generate_silence_pcm,
    generate_sine_pcm,
)


@dataclass
class VadGateCheck:
    gate_id: str
    description: str
    status: str  # PASS, FAIL, WARNING, SKIPPED, PENDING
    detail: str


def run_vad_quality_gate(*, run_real_device: bool = False) -> dict[str, Any]:
    cfg_mgr = ConfigurationManager(project_root=PROJECT_ROOT)
    snap = cfg_mgr.load()
    base_cfg = snap.config
    enabled_cap_cfg = replace(
        base_cfg,
        voice=replace(base_cfg.voice, capture=replace(base_cfg.voice.capture, enabled=True)),
    )
    svc = VoiceActivityService(base_cfg)

    checks: list[VadGateCheck] = []

    def _rec(gid: str, desc: str, status: str, detail: str) -> None:
        checks.append(VadGateCheck(gid, desc, status, detail))

    # 1. Config & privacy locks
    vv = base_cfg.voice.vad
    _rec(
        "01_vad_config_privacy",
        "VAD configuration preserves privacy locks and valid hysteresis",
        "PASS" if (vv.enabled and not vv.save_audio and not vv.log_audio_payload and vv.fixed_onset_dbfs > vv.fixed_offset_dbfs) else "FAIL",
        f"onset={vv.fixed_onset_dbfs}, offset={vv.fixed_offset_dbfs}, save_audio={vv.save_audio}",
    )

    # 2. Fixed 20ms frame splitting across uneven chunk sizes
    pcm_raw = generate_sine_pcm(duration_seconds=0.53)  # 8480 samples = 26 full + 160-sample tail
    splitter = FrameSplitter(frame_duration_ms=20)
    frames = splitter.feed(pcm_raw[:100]) + splitter.feed(pcm_raw[100:440]) + splitter.feed(pcm_raw[440:1140]) + splitter.feed(pcm_raw[1140:])
    tail = splitter.flush_partial()
    total_reconstructed = sum(len(f.pcm_payload) for f in frames) + (len(tail.pcm_payload) if tail else 0)
    _rec(
        "02_frame_splitting_exact",
        "FrameSplitter preserves all samples across uneven chunks and tags trailing partial",
        "PASS" if (len(frames) == 26 and tail is not None and tail.is_partial and tail.sample_count == 160 and total_reconstructed == len(pcm_raw)) else "FAIL",
        f"full={len(frames)}, tail_samples={tail.sample_count if tail else 0}",
    )

    # 3. Digital silence & low constant noise
    sil = svc.analyze_pcm(build_vad_scenario("digital_silence").pcm_bytes)
    low = svc.analyze_pcm(build_vad_scenario("low_constant_noise").pcm_bytes)
    _rec(
        "03_silence_no_activity",
        "Digital silence and quiet noise classified NO_ACTIVITY cleanly",
        "PASS" if (sil.status == DetectorState.NO_ACTIVITY and low.status == DetectorState.NO_ACTIVITY) else "FAIL",
        f"silence={sil.status.value}, low_noise={low.status.value}",
    )

    # 4. Isolated transient click rejection
    click_res = svc.analyze_pcm(build_vad_scenario("transient_click").pcm_bytes)
    _rec(
        "04_impulse_rejection",
        "Single 20ms click rejected without false utterance onset",
        "PASS" if click_res.status == DetectorState.NO_ACTIVITY else "FAIL",
        f"status={click_res.status.value}",
    )

    # 5. Immediate onset preservation without losing first words
    imm = svc.analyze_pcm(build_vad_scenario("immediate_onset").pcm_bytes)
    _rec(
        "05_immediate_startup_onset",
        "Immediate speech at sample 0 preserved cleanly",
        "PASS" if (imm.status == DetectorState.COMPLETED and imm.speech_start_sample == 0 and imm.segment_start_sample == 0) else "FAIL",
        f"speech_start={imm.speech_start_sample}, seg_start={imm.segment_start_sample}",
    )

    # 6. Pre-roll and post-roll preservation
    pr_scen = build_vad_scenario("clean_utterance_with_preroll")
    pr_res = svc.analyze_pcm(pr_scen.pcm_bytes)
    _rec(
        "06_preroll_and_postroll",
        "Pre-roll and post-roll boundaries protect onset and trailing consonants",
        "PASS"
        if (
            pr_res.status == DetectorState.COMPLETED
            and pr_res.pre_roll_retained_ms >= 280.0
            and pr_res.post_roll_retained_ms >= 180.0
            and pr_res.segment_start_sample < (pr_res.speech_start_sample or 0)
        )
        else "FAIL",
        f"pre={pr_res.pre_roll_retained_ms}ms, post={pr_res.post_roll_retained_ms}ms",
    )

    # 7. Internal pauses preserved continuously
    pause_res = svc.analyze_pcm(build_vad_scenario("paused_speech").pcm_bytes)
    _rec(
        "07_internal_pause_preservation",
        "Internal 350ms speech pauses retained continuously inside one segment",
        "PASS" if (pause_res.status == DetectorState.COMPLETED and pause_res.retained_duration_ms >= 1300.0) else "FAIL",
        f"retained_ms={pause_res.retained_duration_ms}",
    )

    # 8. Adaptive noise floor freezes during speech and invalidates on device change
    est = AdaptiveNoiseEstimator(history_frames=50, device_id="dev_a")
    for _ in range(10):
        est.observe_quiet_frame(-60.0, allow_update=True)
    frozen_before = est.current_estimate().noise_floor_dbfs
    est.observe_quiet_frame(-10.0, allow_update=False)
    frozen_after = est.current_estimate().noise_floor_dbfs
    changed = est.ensure_device("dev_b")
    _rec(
        "08_adaptive_noise_freeze_and_reset",
        "AdaptiveNoiseEstimator freezes during active frames and resets on device change",
        "PASS" if (frozen_before == frozen_after and changed and est.current_estimate().noise_floor_dbfs is None) else "FAIL",
        f"frozen={frozen_before}=={frozen_after}, invalidated_on_change={changed}",
    )

    # 9. Excessive ambient noise marks uncertainty and retains bounded audio
    ex_res = svc.analyze_pcm(build_vad_scenario("excessive_noise").pcm_bytes)
    _rec(
        "09_excessive_noise_uncertainty",
        "Excessive background noise flagged UNCERTAIN with bounded retention",
        "PASS" if (ex_res.status == DetectorState.UNCERTAIN and ex_res.review_required and ex_res.usable_for_transcription) else "FAIL",
        f"status={ex_res.status.value}, flags={[f.value for f in ex_res.quality_flags]}",
    )

    # 10. Truncated capture flagged when max duration reached while active
    active_pcm = generate_sine_pcm(duration_seconds=1.5, amplitude=9000)
    trunc = svc.analyze_pcm(active_pcm, stop_reason=StopReason.MAX_DURATION_REACHED)
    _rec(
        "10_max_duration_truncation",
        "Active utterance at hard limit flagged UTTERANCE_POSSIBLY_TRUNCATED",
        "PASS" if (not trunc.complete and any(f.value == "UTTERANCE_POSSIBLY_TRUNCATED" for f in trunc.quality_flags)) else "FAIL",
        f"complete={trunc.complete}, flags={[f.value for f in trunc.quality_flags]}",
    )

    # 11. Mode B live VAD refusal on non-canonical stream (48 kHz stereo)
    live_refused = False
    try:
        LiveVadMonitor(vad_config=vv, native_format=AudioFormat(48000, 2))
    except VadError as exc:
        live_refused = exc.error_code == "VAD_LIVE_MODE_UNAVAILABLE"
    _rec(
        "11_live_mode_format_guard",
        "Live Mode B rejects unresampled 48 kHz stereo without fake support",
        "PASS" if live_refused else "FAIL",
        f"refused={live_refused}",
    )

    # 12. Push-to-talk + Mode B auto-endpoint stops on release & silence without restarting
    ut_pcm = generate_sine_pcm(duration_seconds=0.4) + generate_silence_pcm(duration_seconds=1.0)
    fake = FakeAudioBackend(auto_push_chunks=[(ut_pcm, False)])
    cap = VoiceCaptureManager(config=enabled_cap_cfg, project_root=PROJECT_ROOT, backend=fake)
    ptt = PushToTalkController(cap)
    ptt.press(input_source=TrustedInputSource.DESKTOP_GUI)
    res_ptt = ptt.release()
    cap.shutdown()
    _rec(
        "12_ptt_with_vad_segmentation",
        "Push-to-talk capture integrates UtteranceResult segmentation cleanly on release",
        "PASS" if (res_ptt is not None and res_ptt.success and res_ptt.utterance is not None and res_ptt.utterance.status == DetectorState.COMPLETED) else "FAIL",
        f"utt_status={res_ptt.utterance.status.value if res_ptt and res_ptt.utterance else None}",
    )

    # 13. Cancellation & overflow enforcement
    tok = threading.Event()
    tok.set()
    canc = svc.analyze_pcm(pr_scen.pcm_bytes, cancel_token=tok)
    ovf = svc.analyze_pcm(pr_scen.pcm_bytes, overflowed=True, stop_reason=StopReason.INPUT_OVERFLOW)
    _rec(
        "13_cancel_and_overflow_rejection",
        "Cancelled and overflowed captures blocked from downstream transcription",
        "PASS" if (canc.status == DetectorState.CANCELLED and not canc.usable_for_transcription and not ovf.usable_for_transcription) else "FAIL",
        f"canc_usable={canc.usable_for_transcription}, ovf_usable={ovf.usable_for_transcription}",
    )

    # 14. Doctor integration & honest STT boundary
    rep = run_health_check(config_manager=cfg_mgr)
    comps = {c.identifier: c for c in rep.components}
    _rec(
        "14_doctor_honest_reporting",
        "doctor reports Part 6.2 voice_vad and preserves speech_recognition NOT_IMPLEMENTED",
        "PASS" if ("voice_vad" in comps and comps["voice_vad"].implemented and comps["speech_recognition"].status == "NOT_IMPLEMENTED") else "FAIL",
        f"voice_vad={comps['voice_vad'].status if 'voice_vad' in comps else None}, stt={comps['speech_recognition'].status}",
    )

    # 15. Optional real hardware smoke vs pending 10-utterance human speech evaluation
    if run_real_device:
        from jarvis_lite.voice.sounddevice_backend import SoundDeviceAudioBackend

        real_cap = VoiceCaptureManager(config=enabled_cap_cfg, project_root=PROJECT_ROOT, backend=SoundDeviceAudioBackend())
        try:
            r_live = real_cap.capture_for_duration(
                seconds=1.2,
                trigger_mode="push_to_talk",
                input_source=TrustedInputSource.CLI_ONESHOT,
            )
            _rec(
                "15_real_mic_vad_capture",
                "Real Windows PortAudio microphone capture segments cleanly with VAD",
                "PASS" if (r_live.success and r_live.utterance is not None) else "FAIL",
                f"state={r_live.state.value}, vad_state={r_live.utterance.status.value if r_live.utterance else None}",
            )
        finally:
            real_cap.shutdown()
    else:
        _rec("15_real_mic_vad_capture", "Real Windows PortAudio microphone capture segments cleanly with VAD", "PENDING", "Pass --real-device for live mic smoke.")

    _rec(
        "16_bilingual_human_speech_checkpoint",
        "10 quiet/noisy bilingual user voice recordings (eval_utt_01..10)",
        "PENDING",
        "Awaiting explicit user recording session in Part 6.2/6.3 evaluation.",
    )

    fails = sum(1 for c in checks if c.status == "FAIL")
    pends = sum(1 for c in checks if c.status == "PENDING")
    overall = "FAIL" if fails > 0 else ("VERIFICATION_PENDING" if pends > 0 else "PASS")
    result = {
        "schema_version": "1.0",
        "part": "Phase 06 Part 6.2",
        "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "overall_status": overall,
        "total_checks": len(checks),
        "passed": sum(1 for c in checks if c.status == "PASS"),
        "failed": fails,
        "pending": pends,
        "part_6_3_stt_implemented": False,
        "phase_06_complete": False,
        "checks": [asdict(c) for c in checks],
    }
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run Phase 06 Part 6.2 VAD Quality Gate.")
    parser.add_argument("--full", action="store_true", help="Run full VAD quality gate.")
    parser.add_argument("--real-device", action="store_true", help="Include live real microphone capture gate.")
    parser.add_argument("--save-report", action="store_true", help="Write gate report under data/reports/.")
    parser.add_argument("--json", action="store_true", help="Emit JSON output.")
    args = parser.parse_args(argv)

    rep = run_vad_quality_gate(run_real_device=bool(args.real_device))
    if args.save_report:
        out_dir = PROJECT_ROOT / "data" / "reports"
        out_dir.mkdir(parents=True, exist_ok=True)
        out = out_dir / "part_6_2_vad_gate.json"
        out.write_text(json.dumps(rep, indent=2), encoding="utf-8")
        rep["report_path"] = str(out)

    if args.json:
        print(json.dumps(rep, indent=2))
    else:
        print("=" * 72)
        print("  JARVIS LITE - PHASE 06 PART 6.2 VAD QUALITY GATE")
        print("=" * 72)
        print(f"Overall : {rep['overall_status']} ({rep['passed']}/{rep['total_checks']} PASS, {rep['failed']} FAIL, {rep['pending']} PENDING)")
        for c in rep["checks"]:
            print(f"  [{c['status']:7s}] {c['gate_id']}: {c['detail']}")
        if rep.get("report_path"):
            print(f"Report  : {rep['report_path']}")
        print("=" * 72)
    return 0 if rep["failed"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
