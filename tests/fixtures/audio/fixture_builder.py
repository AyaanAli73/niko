"""Deterministic synthetic PCM audio fixture generators (zero external binaries/NumPy)."""

from __future__ import annotations

import math
import random
from array import array
from dataclasses import dataclass


def generate_sine_pcm(
    *,
    sample_rate: int = 16000,
    duration_seconds: float = 0.5,
    freq_hz: float = 440.0,
    amplitude: int = 10000,
    channels: int = 1,
) -> bytes:
    """Generate deterministic signed little-endian int16 sine wave PCM bytes."""
    total_frames = max(1, int(round(sample_rate * duration_seconds)))
    amp = max(0, min(32767, int(amplitude)))
    arr = array("h", [0] * (total_frames * channels))
    for i in range(total_frames):
        sample = int(round(amp * math.sin(2.0 * math.pi * freq_hz * i / sample_rate)))
        for ch in range(channels):
            arr[i * channels + ch] = sample
    return arr.tobytes()


def generate_silence_pcm(*, sample_rate: int = 16000, duration_seconds: float = 0.5, channels: int = 1) -> bytes:
    """Generate zero-amplitude int16 PCM silence."""
    total_samples = max(1, int(round(sample_rate * duration_seconds))) * channels
    return b"\x00\x00" * total_samples


def generate_noise_pcm(
    *,
    sample_rate: int = 16000,
    duration_seconds: float = 0.5,
    rms_amplitude: int = 80,
    seed: int = 42,
    channels: int = 1,
) -> bytes:
    """Generate seeded deterministic pseudo-random white noise PCM."""
    rng = random.Random(seed)
    total_frames = max(1, int(round(sample_rate * duration_seconds)))
    amp_bound = max(1, min(32767, int(round(rms_amplitude * math.sqrt(3.0)))))
    arr = array("h", [0] * (total_frames * channels))
    for i in range(total_frames):
        val = int(round(rng.uniform(-amp_bound, amp_bound)))
        val = max(-32768, min(32767, val))
        for ch in range(channels):
            arr[i * channels + ch] = val
    return arr.tobytes()


def generate_clipped_pcm(*, sample_rate: int = 16000, duration_seconds: float = 0.5, channels: int = 1) -> bytes:
    """Generate full-scale square/clipped int16 PCM fixture."""
    total_frames = max(1, int(round(sample_rate * duration_seconds)))
    arr = array("h", [0] * (total_frames * channels))
    for i in range(total_frames):
        val = 32767 if (i // 16) % 2 == 0 else -32768
        for ch in range(channels):
            arr[i * channels + ch] = val
    return arr.tobytes()


def generate_impulse_pcm(*, sample_rate: int = 16000, duration_seconds: float = 0.25, peak: int = 20000) -> bytes:
    """Generate unit impulse fixture centered cleanly in silent buffer."""
    total_frames = max(16, int(round(sample_rate * duration_seconds)))
    arr = array("h", [0] * total_frames)
    arr[total_frames // 2] = max(-32768, min(32767, peak))
    return arr.tobytes()


def generate_click_burst_pcm(*, sample_rate: int = 16000, click_ms: float = 20.0, peak: int = 18000) -> bytes:
    """Generate a single brief transient click burst (< onset confirmation window)."""
    return generate_sine_pcm(
        sample_rate=sample_rate,
        duration_seconds=click_ms / 1000.0,
        freq_hz=1200.0,
        amplitude=peak,
        channels=1,
    )


@dataclass(frozen=True)
class SyntheticVadScenario:
    """Named acoustic scenario with authoritative sample boundaries."""

    name: str
    pcm_bytes: bytes
    expected_speech_start_sample: int | None
    expected_speech_end_sample: int | None
    description: str


def build_vad_scenario(name: str) -> SyntheticVadScenario:
    """Build deterministic acoustic scenarios for VAD boundary evaluation."""
    sr = 16000
    if name == "digital_silence":
        pcm = generate_silence_pcm(sample_rate=sr, duration_seconds=1.2)
        return SyntheticVadScenario(name, pcm, None, None, "Pure digital silence.")

    if name == "low_constant_noise":
        pcm = generate_noise_pcm(sample_rate=sr, duration_seconds=1.2, rms_amplitude=40, seed=7)
        return SyntheticVadScenario(name, pcm, None, None, "Quiet room background noise (~ -58 dBFS).")

    if name == "transient_click":
        pre = generate_noise_pcm(sample_rate=sr, duration_seconds=0.4, rms_amplitude=30, seed=11)
        click = generate_click_burst_pcm(sample_rate=sr, click_ms=20.0, peak=16000)
        post = generate_noise_pcm(sample_rate=sr, duration_seconds=0.8, rms_amplitude=30, seed=12)
        return SyntheticVadScenario(name, pre + click + post, None, None, "Single 20ms click inside quiet room.")

    if name == "immediate_onset":
        act = generate_sine_pcm(sample_rate=sr, duration_seconds=0.5, freq_hz=440.0, amplitude=9000)
        tail = generate_silence_pcm(sample_rate=sr, duration_seconds=0.9)
        return SyntheticVadScenario(name, act + tail, 0, int(0.5 * sr), "Immediate activity at sample 0.")

    if name == "clean_utterance_with_preroll":
        lead = generate_noise_pcm(sample_rate=sr, duration_seconds=0.8, rms_amplitude=35, seed=21)
        act = generate_sine_pcm(sample_rate=sr, duration_seconds=0.6, freq_hz=520.0, amplitude=9000)
        tail = generate_noise_pcm(sample_rate=sr, duration_seconds=1.0, rms_amplitude=35, seed=22)
        s0 = len(lead) // 2
        s1 = s0 + len(act) // 2
        return SyntheticVadScenario(name, lead + act + tail, s0, s1, "0.8s quiet lead + 0.6s activity + 1.0s tail.")

    if name == "paused_speech":
        lead = generate_silence_pcm(sample_rate=sr, duration_seconds=0.4)
        part1 = generate_sine_pcm(sample_rate=sr, duration_seconds=0.35, freq_hz=440.0, amplitude=8000)
        pause = generate_silence_pcm(sample_rate=sr, duration_seconds=0.35)
        part2 = generate_sine_pcm(sample_rate=sr, duration_seconds=0.4, freq_hz=500.0, amplitude=8000)
        tail = generate_silence_pcm(sample_rate=sr, duration_seconds=0.9)
        s0 = len(lead) // 2
        s1 = (len(lead) + len(part1) + len(pause) + len(part2)) // 2
        return SyntheticVadScenario(name, lead + part1 + pause + part2 + tail, s0, s1, "Two bursts with 350ms internal pause.")

    if name == "quiet_then_loud":
        lead = generate_noise_pcm(sample_rate=sr, duration_seconds=0.4, rms_amplitude=20, seed=31)
        quiet = generate_sine_pcm(sample_rate=sr, duration_seconds=0.3, freq_hz=350.0, amplitude=600)
        loud = generate_sine_pcm(sample_rate=sr, duration_seconds=0.4, freq_hz=440.0, amplitude=10000)
        tail = generate_silence_pcm(sample_rate=sr, duration_seconds=0.9)
        s0 = len(lead) // 2
        s1 = (len(lead) + len(quiet) + len(loud)) // 2
        return SyntheticVadScenario(name, lead + quiet + loud + tail, s0, s1, "Quiet onset (~ -38 dBFS) transitioning louder.")

    if name == "excessive_noise":
        pcm = generate_noise_pcm(sample_rate=sr, duration_seconds=1.0, rms_amplitude=4000, seed=99)
        return SyntheticVadScenario(name, pcm, None, None, "Sustained excessive background noise (~ -18 dBFS).")

    if name == "clipped_activity":
        lead = generate_silence_pcm(sample_rate=sr, duration_seconds=0.4)
        act = generate_clipped_pcm(sample_rate=sr, duration_seconds=0.4)
        tail = generate_silence_pcm(sample_rate=sr, duration_seconds=0.9)
        s0 = len(lead) // 2
        s1 = s0 + len(act) // 2
        return SyntheticVadScenario(name, lead + act + tail, s0, s1, "Full-scale clipped burst.")

    raise ValueError(f"Unknown synthetic VAD scenario '{name}'.")
