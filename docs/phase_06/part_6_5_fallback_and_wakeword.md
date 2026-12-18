# Phase 06, Part 6.5 — Speech Provider Management, Optional Vosk & Hey Jarvis Wake Word

## Summary of Implementation
- **Speech Provider Management & Optional Vosk**:
  - `jarvis_lite/voice/recognition/{provider_policy,provider_registry,provider_selection,fallback_policy,vosk_asset_manager,vosk_worker,vosk_provider}.py`
  - Supports `whisper_cpp` (multilingual default) plus optional single-language `vosk_hi`, `vosk_en_us`, and `vosk_en_in` with explicit `ProviderReadinessState` reporting, manual fallback default (`verified_fallback` capped at 1 retry on technical failure), critical-value conflict detection (`STT_PROVIDER_CONFLICT`), and isolated JSON-over-stdin/stdout `vosk_worker.py` inside Win32 `WindowsJobObject`.
- **Optional Hey Jarvis Wake-Word Subsystem**:
  - `jarvis_lite/voice/wakeword/` (`models`, `asset_manager`, `provider`, `openwakeword_backend`, `detector`, `resource_policy`, `lifecycle`, `activation_controller`, `diagnostics`).
  - Enforces Push-to-Talk default (`enable_on_application_startup=false`), explicit user opt-in, `80 ms` (`2560`-byte) frame assembly, debounced threshold/hysteresis/cooldown, bounded rolling pre-roll (`<= 1000 ms` RAM only), manual PTT handoff, playback/recognition suspension hooks, emergency-stop lock, and zero direct wake-to-tool execution.
- **Evaluation, Benchmarking & Final Gate**:
  - `jarvis_lite/voice/evaluation/` (`corpus_loader`, `recognition_metrics`, `provider_comparison`, `wakeword_evaluator`, `resource_benchmark`, `report_builder`).
  - CLIs: `scripts/{inspect_stt_providers,prepare_vosk_model,inspect_wakeword,prepare_wakeword,wakeword_smoke_test,evaluate_voice_commands,benchmark_voice_idle,voice_quality_gate}.py` and `scripts/run_voice_checks.ps1`.

## Python 3.14.4 Compatibility Findings
- `vosk==0.3.45` (`--only-binary=:all: --dry-run`): `vosk` wheel exists for `win_amd64`, but strict binary-only resolution stops on transitive `srt` (source tarball only on PyPI). Optional `vosk` stays uninstalled (`requirements/voice-vosk.txt`).
- `openwakeword==0.6.0` + `onnxruntime==1.32.0` (`--only-binary=:all: --dry-run`): Resolves Python `3.14` Windows x64 wheels (`numpy`, `scipy`, `scikit-learn`, `onnxruntime` CPU). Kept optional (`requirements/voice-wakeword.txt`) so baseline Push-to-Talk consumes zero extra memory/disk. Pretrained wake model (`hey_jarvis_v0.1.onnx`) carries **`CC BY-NC-SA 4.0`** non-commercial licensing separate from `Apache-2.0` code/feature weights.
