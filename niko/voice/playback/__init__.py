"""Asynchronous speech scheduling, sentence chunking, & half-duplex coordination (Part 7.4)."""

from niko.voice.playback.microphone_coordinator import MicrophoneCoordinator
from niko.voice.playback.models import (
    InterruptionOutcome,
    SpeechChunk,
    SpeechJob,
    SpeechLifecycleState,
    SpeechPlaybackResult,
    SpeechPriority,
)
from niko.voice.playback.sentence_chunker import chunk_text_for_speech
from niko.voice.playback.speech_scheduler import AsyncSpeechScheduler

__all__ = [
    "AsyncSpeechScheduler",
    "InterruptionOutcome",
    "MicrophoneCoordinator",
    "SpeechChunk",
    "SpeechJob",
    "SpeechLifecycleState",
    "SpeechPlaybackResult",
    "SpeechPriority",
    "chunk_text_for_speech",
]
