"""Tests for Part 7.4 SpeechPriority ordering, FIFO tie-breaking, and safe preemption."""

from __future__ import annotations

import threading
from pathlib import Path

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.core.resource_budget import ResourceBudgetManager
from jarvis_lite.voice.playback.models import SpeechLifecycleState, SpeechPriority
from jarvis_lite.voice.synthesis import SpeechResult, SpeechWaveform, TtsSynthesisStatus
from jarvis_lite.voice.tts import SpeechSynthesisService


def _fake_waveform() -> SpeechWaveform:
    return SpeechWaveform(
        sample_rate=24000,
        channels=1,
        frame_count=600,
        duration_ms=25.0,
        peak_abs=0.1,
        clipped_samples=0,
        pcm16_bytes=b"\x01\x00" * 600,
    )


def test_priority_ordering_and_fifo_tiebreak(tmp_path: Path) -> None:
    root = Path(__file__).resolve().parents[1]
    cfg = ConfigurationManager(project_root=root).load(
        runtime_overrides={"voice": {"tts": {"enabled": True, "queue": {"maximum_pending_jobs": 6}}}}
    ).config
    budget = ResourceBudgetManager(cfg.performance, target_dir=tmp_path)
    svc = SpeechSynthesisService(config=cfg, project_root=root, budget_manager=budget)

    order: list[str] = []
    block_first = threading.Event()
    first_entered = threading.Event()
    wf = _fake_waveform()

    def _synth(req):
        if "Blocker" in req.text:
            first_entered.set()
            block_first.wait(timeout=2.0)
        order.append(req.text)
        return SpeechResult(
            request_id=req.request_id,
            provider_id="kokoro_onnx",
            model_id="kokoro",
            voice_id="bm_george",
            language=req.requested_language,
            status=TtsSynthesisStatus.SYNTHESIZED,
            sample_rate=24000,
            channels=1,
            audio_frame_count=600,
            audio_duration_ms=25.0,
            waveform=wf,
        )

    svc._scheduler._synthesizer_fn = _synth  # type: ignore[assignment]
    try:
        f_block = svc.speak_async("Blocker job.", play=False, priority=SpeechPriority.OPTIONAL_PROGRESS)
        assert first_entered.wait(timeout=2.0)

        f_low = svc.speak_async("Low progress.", play=False, priority=SpeechPriority.OPTIONAL_PROGRESS)
        f_mid1 = svc.speak_async("Result one.", play=False, priority=SpeechPriority.FINAL_RESULT)
        f_mid2 = svc.speak_async("Result two.", play=False, priority=SpeechPriority.FINAL_RESULT)
        f_high = svc.speak_async("Confirm action.", play=False, priority=SpeechPriority.CONFIRMATION)
        block_first.set()

        for f in (f_block, f_low, f_mid1, f_mid2, f_high):
            f.result(timeout=5.0)

        assert order.index("Confirm action.") < order.index("Result one.")
        assert order.index("Result one.") < order.index("Result two.")
        assert order.index("Result two.") < order.index("Low progress.")
    finally:
        block_first.set()
        svc.shutdown()


def test_higher_priority_preempts_queued_lower_priority(tmp_path: Path) -> None:
    root = Path(__file__).resolve().parents[1]
    cfg = ConfigurationManager(project_root=root).load(
        runtime_overrides={
            "voice": {
                "tts": {
                    "enabled": True,
                    "queue": {"allow_priority_preemption": True},
                }
            }
        }
    ).config
    budget = ResourceBudgetManager(cfg.performance, target_dir=tmp_path)
    svc = SpeechSynthesisService(config=cfg, project_root=root, budget_manager=budget)
    entered = threading.Event()
    release = threading.Event()
    wf = _fake_waveform()

    def _synth(req):
        if "Old progress" in req.text:
            entered.set()
            release.wait(timeout=2.0)
        return SpeechResult(
            request_id=req.request_id,
            provider_id="kokoro_onnx",
            model_id="kokoro",
            voice_id="bm_george",
            language=req.requested_language,
            status=TtsSynthesisStatus.SYNTHESIZED,
            sample_rate=24000,
            channels=1,
            audio_frame_count=600,
            audio_duration_ms=25.0,
            waveform=wf,
        )

    svc._scheduler._synthesizer_fn = _synth  # type: ignore[assignment]
    try:
        f_old = svc.speak_async("Old progress. Second sentence.", play=False, priority=SpeechPriority.OPTIONAL_PROGRESS)
        assert entered.wait(timeout=2.0)
        f_crit = svc.speak_async("Critical stop notice.", play=False, priority=SpeechPriority.CRITICAL_NOTICE)
        release.set()
        res_old = f_old.result(timeout=5.0)
        res_crit = f_crit.result(timeout=5.0)
        assert res_crit.status == SpeechLifecycleState.COMPLETED
        assert res_old.status in {SpeechLifecycleState.CANCELLED, SpeechLifecycleState.COMPLETED}
    finally:
        release.set()
        svc.shutdown()
