"""Phase 06 Part 6.5 offline voice evaluation, provider comparison, & readiness reporting."""

from jarvis_lite.voice.evaluation.corpus_loader import (
    CANONICAL_PHASE_06_TEN_COMMANDS,
    RecordedEvaluationSample,
    load_jsonl_cases,
    load_recorded_audio_eval_manifest,
)
from jarvis_lite.voice.evaluation.provider_comparison import evaluate_provider_on_samples
from jarvis_lite.voice.evaluation.recognition_metrics import (
    FractionMetric,
    compute_cer,
    compute_wer,
    normalize_eval_text,
)
from jarvis_lite.voice.evaluation.report_builder import (
    build_phase_06_readiness_report,
    compute_source_and_config_fingerprints,
    save_readiness_report,
)
from jarvis_lite.voice.evaluation.resource_benchmark import run_idle_voice_benchmark
from jarvis_lite.voice.evaluation.wakeword_evaluator import evaluate_wakeword_sequences

__all__ = [
    "CANONICAL_PHASE_06_TEN_COMMANDS",
    "FractionMetric",
    "RecordedEvaluationSample",
    "build_phase_06_readiness_report",
    "compute_cer",
    "compute_source_and_config_fingerprints",
    "compute_wer",
    "evaluate_provider_on_samples",
    "evaluate_wakeword_sequences",
    "load_jsonl_cases",
    "load_recorded_audio_eval_manifest",
    "normalize_eval_text",
    "run_idle_voice_benchmark",
    "save_readiness_report",
]
