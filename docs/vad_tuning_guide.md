# VAD Tuning & Diagnostics Guide (Phase 06, Part 6.2)

## Inspecting Current Signal & Threshold Behavior (Read-Only)
```powershell
.\.venv\Scripts\python.exe -m scripts.inspect_vad --status --thresholds --limits --policies
```

## Safe Quiet-Room Statistical Calibration
If `[voice.capture].enabled = true`, you can run a bounded 0.8s quiet-room check (`voice.calibrate_noise` or `"calibrate microphone"` in shell). Audio is discarded immediately after computing quiet-frame percentiles (`NoiseEstimate`).

## Tuning Parameters in `[voice.vad]` (`config/config.toml`)
- **Quiet voices / distant laptop mics**: Lower `fixed_onset_dbfs` slightly (e.g., `-46.0`) and `fixed_offset_dbfs` (`-52.0`), preserving at least `>= 2 dB` hysteresis gap.
- **Noisy rooms (fan / AC)**: Increase `adaptive_onset_margin_db` (`12.0`) and `adaptive_offset_margin_db` (`7.0`) so steady noise raises the active threshold automatically.
- **First-word or trailing consonant protection**: Keep `pre_roll_ms >= 300` and `post_roll_ms >= 200`, and keep `conservative_trimming = true` + `retain_full_capture_on_uncertainty = true` so quiet negations (`not`, `mat`, `nahi`) are never silently stripped.
- **Natural pauses in multi-word commands**: Keep `trailing_silence_ms >= 800` so brief pauses in commands like `"Jarvis ... Chrome kholo"` stay intact in one segment.
