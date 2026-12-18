# Phase 06, Part 6.2 — Voice Activity Detection & Utterance Segmentation

- **Prompt ID**: `JARVIS-P06-002`
- **Status**: `VERIFICATION_PENDING` (Implementation & synthetic/hardware-capture checks complete; `15/16` quality-gate checks `PASS`, `1` `PENDING` awaiting user's 10-utterance human voice evaluation session `eval_utt_01..10`)
- **Scope Boundary**: Fixed-duration `20 ms` PCM framing, overflow-safe RMS/peak/ZCR/clipping analysis, adaptive quiet-frame noise estimation, hysteresis thresholding, pre-roll (`300 ms`), internal pause preservation, trailing silence endpointing (`800 ms`), post-roll (`200 ms`), conservative uncertainty retention, Mode B wait-free live queue monitor, audio quality flags, `UtteranceResult` boundary (`SpeechRecognitionProvider`), Tkinter VAD meter updates, CLI utilities, and `doctor` integration.
- **Explicitly Deferred**: Part 6.3 (`whisper.cpp` offline STT) and Part 6.4 (`Hinglish` post-STT normalization) remain unimplemented (`speech_recognition` / `future.voice.stt` = `NOT_IMPLEMENTED`).

## Implemented Components
- **Package**: `jarvis_lite/voice/activity/` (`errors.py`, `models.py`, `frame_splitter.py`, `energy_detector.py`, `noise_estimator.py`, `threshold_policy.py`, `ring_buffer.py`, `state_machine.py`, `endpoint_detector.py`, `quality_assessment.py`, `segment_builder.py`, `service.py`, `diagnostics.py`, `__init__.py`) + public facade [vad.py](file:///d:/ai%20bot/jarvis_lite/voice/vad.py).
- **Integrations**: `[voice.vad]` (`VoiceVadConfig`), [capture.py](file:///d:/ai%20bot/jarvis_lite/voice/capture.py) (`UtteranceResult` & `LiveVadMonitor`), [voice_capture_panel.py](file:///d:/ai%20bot/jarvis_lite/interface/voice_capture_panel.py), [voice_commands.py](file:///d:/ai%20bot/jarvis_lite/commands/handlers/voice_commands.py) (`voice.vad_status`, `voice.calibrate_noise`), [voice.py](file:///d:/ai%20bot/jarvis_lite/brain/rules/voice.py), and [health.py](file:///d:/ai%20bot/jarvis_lite/core/health.py) (`voice_vad`).
- **Utilities, Fixtures & Suites**: `scripts/{inspect_vad.py,vad_smoke_test.py,benchmark_vad.py,prepare_audio_fixtures.py,vad_quality_gate.py}`, `tests/fixtures/audio/{fixture_builder.py,vad_cases.jsonl,README.md}`, and `11` test files (`29` tests).

## Observed Verification & Benchmark Results (`Python 3.14.4` x64, Windows 11)
- **Synthetic 100-Iteration Benchmark (`scripts.benchmark_vad --synthetic --iterations 100 --save-report`)**:
  - Detector init: `0.027 ms`
  - Frame latency (20 ms budget): median **`0.1046 ms`**, P95 **`0.1372 ms`**
  - Utterance median (`2400 ms` scenario): **`12.868 ms`** (`RTF = 0.005362`)
  - Memory: baseline `31.65 MB`, peak `39.94 MB`, pre-roll ring buffer `9600` bytes (`9.38 KiB`), idle mic worker `False`
  - Synthetic 9-scenario accuracy: `0` false active detections, `0` missed active regions, `1/9` (`11.11%`) flagged `UNCERTAIN` (`excessive_noise` retained cleanly)
- **Live Hardware VAD Smoke (`scripts.vad_smoke_test --real-device --push-to-talk --seconds 1.5`)**: `[MME] Microphone Array (Realtek(R) Au`, `16 kHz / 1 ch / int16`, `1.24 s`, `rms=-46.69 dBFS`, `peak=-24.76 dBFS`, `overflowed=False`, `wav_path=null`.
- **Quality Gate (`scripts.vad_quality_gate --full --real-device --save-report`)**: `VERIFICATION_PENDING` (`15/16 PASS, 0 FAIL, 1 PENDING`).
- **Part 6.2 Suite**: `29 passed in 8.10s`.
