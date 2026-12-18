"""Niko Phase 06 Part 6.2 Voice Activity Detection & Segmentation subpackage."""

from niko.voice.activity.diagnostics import collect_vad_diagnostics
from niko.voice.activity.endpoint_detector import EndpointDetector, EndpointSummary
from niko.voice.activity.energy_detector import VAD_DBFS_FLOOR, compute_frame_features
from niko.voice.activity.errors import VAD_ERROR_CODES, VadError
from niko.voice.activity.frame_splitter import FrameSplitter
from niko.voice.activity.models import (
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
from niko.voice.activity.noise_estimator import AdaptiveNoiseEstimator
from niko.voice.activity.quality_assessment import assess_utterance_quality
from niko.voice.activity.ring_buffer import PreRollRingBuffer
from niko.voice.activity.segment_builder import build_utterance_segment
from niko.voice.activity.service import LiveVadMonitor, VoiceActivityService
from niko.voice.activity.state_machine import transition_detector_state
from niko.voice.activity.threshold_policy import resolve_effective_thresholds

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
