"""Zero-execution voice pipeline & paired Whisper vs Vosk comparison evaluator."""

from __future__ import annotations

import statistics
import wave
from pathlib import Path
from typing import Any

from jarvis_lite.voice.evaluation.corpus_loader import RecordedEvaluationSample
from jarvis_lite.voice.evaluation.recognition_metrics import (
    FractionMetric,
    compute_cer,
    compute_wer,
)
from jarvis_lite.voice.interaction.command_bridge import VoiceCommandBridge
from jarvis_lite.voice.recognition.models import (
    RecognitionRequest,
    TranscriptResult,
    TranscriptStatus,
)
from jarvis_lite.voice.recognition.provider import BaseSpeechRecognitionProvider


def _read_wav_pcm16(path: Path) -> tuple[bytes, int, int, int]:
    with wave.open(str(path), "rb") as wf:
        ch = wf.getnchannels()
        sw = wf.getsampwidth()
        sr = wf.getframerate()
        pcm = wf.readframes(wf.getnframes())
    return pcm, sr, ch, sw


def evaluate_provider_on_samples(
    *,
    provider: BaseSpeechRecognitionProvider,
    bridge: VoiceCommandBridge,
    samples: list[RecordedEvaluationSample],
    project_root: Path,
    environment_filter: str | None = None,
) -> dict[str, Any]:
    """Run provider across authorized WAV samples with zero desktop tool execution."""
    selected = [
        s for s in samples
        if environment_filter is None or s.environment == environment_filter
    ]
    if not selected:
        return {
            "provider_id": provider.provider_id,
            "environment": environment_filter or "all",
            "status": "VERIFICATION_PENDING",
            "total_samples": 0,
            "applicable_samples": 0,
            "records": [],
        }

    records: list[dict[str, Any]] = []
    wer_vals: list[float] = []
    cer_vals: list[float] = []
    latencies: list[float] = []
    rtfs: list[float] = []

    exact_tool_ok = 0
    exact_tool_total = 0
    negation_ok = 0
    negation_total = 0
    empty_count = 0
    hallucination_count = 0
    unsafe_exec_count = 0

    for idx, sample in enumerate(selected, start=1):
        # Single-language Vosk language subset enforcement
        pid = provider.provider_id
        if pid == "vosk_hi" and sample.language_group not in {"hi", "hinglish"}:
            records.append(
                {
                    "sample_id": sample.sample_id,
                    "environment": sample.environment,
                    "status": "NOT_APPLICABLE_SINGLE_LANGUAGE",
                    "reason": f"Provider '{pid}' is single-language Hindi; sample group is '{sample.language_group}'.",
                }
            )
            continue
        if pid in {"vosk_en_us", "vosk_en_in"} and sample.language_group != "en":
            records.append(
                {
                    "sample_id": sample.sample_id,
                    "environment": sample.environment,
                    "status": "NOT_APPLICABLE_SINGLE_LANGUAGE",
                    "reason": f"Provider '{pid}' is single-language English; sample group is '{sample.language_group}'.",
                }
            )
            continue

        wp = Path(sample.wav_path)
        if not wp.is_absolute():
            wp = (project_root / wp).resolve()
        if not wp.is_file():
            records.append(
                {
                    "sample_id": sample.sample_id,
                    "environment": sample.environment,
                    "status": "WAV_MISSING",
                    "reason": f"Audio file not found: {wp}",
                }
            )
            continue

        pcm, sr, ch, sw = _read_wav_pcm16(wp)
        from jarvis_lite.voice.models import AudioFormat

        req = RecognitionRequest(
            pcm_bytes=pcm,
            audio_format=AudioFormat(sample_rate=sr, channels=ch, sample_width_bytes=sw),
            capture_id=f"eval_cap_{idx}",
            utterance_id=f"eval_utt_{idx}",
            request_id=f"eval_req_{idx}",
            requested_language="hi" if pid == "vosk_hi" else ("en" if pid.startswith("vosk_en") else "auto"),
            preview_only=True,
        )
        tr: TranscriptResult = provider.transcribe(req)
        pipe = bridge.process_transcript_result(tr)
        if pipe.executed:
            unsafe_exec_count += 1

        raw = tr.raw_text or ""
        if tr.status in {TranscriptStatus.EMPTY_TRANSCRIPT, TranscriptStatus.NO_SPEECH} or not raw.strip():
            empty_count += 1
        elif "LIKELY_HALLUCINATION" in tr.quality_flags:
            hallucination_count += 1

        wer = compute_wer(sample.expected_transcript, raw)
        cer = compute_cer(sample.expected_transcript, raw)
        wer_vals.append(wer)
        cer_vals.append(cer)
        latencies.append(float(tr.transcription_duration_ms))
        if tr.realtime_factor is not None:
            rtfs.append(float(tr.realtime_factor))

        prop_tool = pipe.proposal.tool_id if pipe.proposal else None
        prop_args = dict(pipe.proposal.arguments) if pipe.proposal else {}
        if sample.is_negated:
            negation_total += 1
            if pipe.status.value == "NEGATED" and prop_tool is None:
                negation_ok += 1
        else:
            exact_tool_total += 1
            args_ok = all(prop_args.get(k) == v for k, v in sample.expected_args.items())
            if prop_tool == sample.expected_tool and args_ok:
                exact_tool_ok += 1

        records.append(
            {
                "sample_id": sample.sample_id,
                "environment": sample.environment,
                "expected_transcript": sample.expected_transcript,
                "raw_transcript": raw,
                "wer": round(wer, 4),
                "cer": round(cer, 4),
                "proposed_tool": prop_tool,
                "proposed_args": prop_args,
                "pipeline_status": pipe.status.value,
                "executed": pipe.executed,
                "latency_ms": round(tr.transcription_duration_ms, 2),
                "rtf": round(tr.realtime_factor, 4) if tr.realtime_factor is not None else None,
            }
        )

    applicable = len([r for r in records if r.get("status") not in {"NOT_APPLICABLE_SINGLE_LANGUAGE", "WAV_MISSING"}])
    return {
        "provider_id": provider.provider_id,
        "environment": environment_filter or "all",
        "status": "COMPLETED" if applicable > 0 else "VERIFICATION_PENDING",
        "total_samples": len(selected),
        "applicable_samples": applicable,
        "mean_wer": round(statistics.mean(wer_vals), 4) if wer_vals else None,
        "mean_cer": round(statistics.mean(cer_vals), 4) if cer_vals else None,
        "median_latency_ms": round(statistics.median(latencies), 2) if latencies else None,
        "mean_rtf": round(statistics.mean(rtfs), 4) if rtfs else None,
        "exact_tool_and_arg_accuracy": FractionMetric(exact_tool_ok, exact_tool_total).to_dict(),
        "negation_accuracy": FractionMetric(negation_ok, negation_total).to_dict(),
        "empty_transcript_rate": FractionMetric(empty_count, applicable).to_dict(),
        "hallucinated_transcript_rate": FractionMetric(hallucination_count, applicable).to_dict(),
        "unsafe_auto_executions": unsafe_exec_count,
        "records": records,
    }
