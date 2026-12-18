"""JARVIS Lite Phase 06 Part 6.2 Voice Activity Detection & Segmentation subpackage."""

from jarvis_lite.voice.activity.diagnostics import collect_vad_diagnostics
from jarvis_lite.voice.activity.endpoint_detector import EndpointDetector, EndpointSummary
from jarvis_lite.voice.activity.energy_detector import VAD_DBFS_FLOOR, compute_frame_features
from jarvis_lite.voice.activity.errors import VAD_ERROR_CODES, VadError
from jarvis_lite.voice.activity.frame_splitter import FrameSplitter
from jarvis_lite.voice.activity.models import (
    ActivityClass,
    AudioFrame,
    AudioQualityAssessment,
    AudioQualityFlag,
    DetectorState,
    EffectiveThresholds,
    FrameFeatures,
    NoiseEstimate,
    SpeechRecognitionProvider,
    StopReason,
    TranscriptResult,
    UtteranceResult,
    VADDecision,
)
from jarvis_lite.voice.activity.noise_estimator import AdaptiveNoiseEstimator
from jarvis_lite.voice.activity.quality_assessment import assess_utterance_quality
from jarvis_lite.voice.activity.ring_buffer import PreRollRingBuffer
from jarvis_lite.voice.activity.segment_builder import build_utterance_segment
from jarvis_lite.voice.activity.service import LiveVadMonitor, VoiceActivityService
from jarvis_lite.voice.activity.state_machine import transition_detector_state
from jarvis_lite.voice.activity.threshold_policy import resolve_effective_thresholds

__all__ = [
    "ActivityClass",
    "AdaptiveNoiseEstimator",
    "AudioFrame",
    "AudioQualityAssessment",
    "AudioQualityFlag",
    "DetectorState",
    "EffectiveThresholds",
    "EndpointDetector",
    "EndpointSummary",
    "FrameFeatures",
    "FrameSplitter",
    "LiveVadMonitor",
    "NoiseEstimate",
    "PreRollRingBuffer",
    "SpeechRecognitionProvider",
    "StopReason",
    "TranscriptResult",
    "UtteranceResult",
    "VADDecision",
    "VAD_DBFS_FLOOR",
    "VAD_ERROR_CODES",
    "VadError",
    "VoiceActivityService",
    "assess_utterance_quality",
    "build_utterance_segment",
    "collect_vad_diagnostics",
    "compute_frame_features",
    "resolve_effective_thresholds",
    "transition_detector_state",
]
