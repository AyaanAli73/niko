# Voice Activity Detection (Phase 06, Part 6.2)

## Overview
`jarvis_lite/voice/vad.py` (`jarvis_lite/voice/activity/`) implements lightweight, CPU-only adaptive voice activity detection (VAD) and segmentation without NumPy, `audioop`, PyTorch, or downloaded neural VAD models.

## Signal Processing Pipeline
1. **Canonical Input Contract**: Expects `16000 Hz / 1 channel / little-endian int16` PCM (reusing Part 6.1's verified downmixer & anti-aliased windowed-sinc resampler when native devices capture at `44.1 kHz` or `48 kHz`).
2. **Fixed-Duration Frame Splitting**: `FrameSplitter` slices incoming PCM blocks into `20 ms` (`320` samples / `640` bytes) frames tagged with exact sample indices (`start_sample`..`end_sample`), preserving partial tail frames without injecting fabricated silence samples into the output PCM.
3. **Frame Measurements**: Computes integer-overflow-safe `RMS` and finite `dBFS` (floor `-120.0 dBFS`), peak level, clipping counts, DC offset ratio, and zero-crossing rate (`compute_frame_features`).
4. **Adaptive Background Noise Estimation**: `AdaptiveNoiseEstimator` tracks a rolling `35th`-percentile smoothed energy estimate across eligible non-clipped quiet frames (`noise_history_frames = 100`), freezes during active speech so voices do not raise the noise floor, and resets automatically if microphone hardware changes.
5. **Hysteresis Thresholds & Conservative Classification**:
   - `onset = max(-42.0, noise_floor + 10.0)`
   - `offset = max(-48.0, noise_floor + 6.0)`
   - Enforces `onset - offset >= 2.0 dB` and flags stationary loud noise (`> -28.0 dBFS`) as `EXCESSIVE_BACKGROUND_NOISE` / `UNCERTAIN`.
6. **Important Acoustic Limitations**: Energy detection measures acoustic activity, **not** confirmed human speech or speaker identity. Loud music, fans, clicks exceeding `60 ms`, or background television may trigger activity candidates. Quiet spoken words near threshold stay conservatively retained for downstream transcription review (`Part 6.3`).
