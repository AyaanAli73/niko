"""Asynchronous speech scheduling, sentence chunking, & half-duplex coordination (Part 7.4)."""

from jarvis_lite.voice.playback.microphone_coordinator import MicrophoneCoordinator
from jarvis_lite.voice.playback.models import (
    InterruptionOutcome,
    SpeechChunk,
    SpeechJob,
    SpeechLifecycleState,
    SpeechPlaybackResult,
    SpeechPriority,
)
from jarvis_lite.voice.playback.sentence_chunker import chunk_text_for_speech
from jarvis_lite.voice.playback.speech_scheduler import AsyncSpeechScheduler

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
