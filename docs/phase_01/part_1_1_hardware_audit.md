# Phase 01, Part 1.1 — Hardware Audit & System Diagnostics

## Purpose
The hardware audit (`diagnostics/`) is a standalone, read-only Windows diagnostic utility that inspects the host machine's OS, CPU, RAM, storage, GPU, audio devices, and development prerequisites, runs a short low-impact performance baseline, and deterministically recommends a JARVIS Lite performance profile (`Ultra Lite`, `Balanced`, or `Enhanced`).

## Supported Platforms
- **Target**: Windows 10 / 11 x64 with 64-bit Python 3.14+
- **Privileges**: Standard user account (no administrator privileges required)

## Dependencies
- **Standard Library**: Runs out-of-the-box using Python's standard library (`ctypes`, `subprocess`, `shutil`, `platform`, `json`, `argparse`, `unittest`).
- **Optional / Recommended**:
  - `psutil` (for CPU utilization sampling and swap statistics)
  - `pytest` (for running the test suite with pytest)

Install audit dependencies with:
```powershell
python -m pip install -r requirements-audit.txt
```

## How to Run
Run the default 5-second idle audit:
```powershell
python -m scripts.hardware_audit
```

Collect an idle baseline:
```powershell
python -m scripts.hardware_audit --sample-seconds 5 --scenario idle
```

Collect a browser-open baseline (open Chrome and Task Manager manually first):
```powershell
python -m scripts.hardware_audit --sample-seconds 10 --scenario browser-open
```

Other options:
```powershell
python -m scripts.hardware_audit --help
python -m scripts.hardware_audit --json-only
python -m scripts.hardware_audit --no-color --output-dir data/diagnostics
```

## How to Run Tests
```powershell
python -m unittest discover -s tests -v
```
Or with `pytest` (if installed):
```powershell
python -m pytest -v
```

## Performance Profiles
- **Ultra Lite**: ~4 GiB RAM or limited available memory. Rules-first, push-to-talk STT, SAPI/Piper TTS, local LLM disabled by default.
- **Balanced**: >= ~8 GiB RAM, >= 4 logical threads, >= 3 GiB available RAM. Qwen2.5-0.5B-Instruct Q4 GGUF + Whisper Tiny + Kokoro 82M ONNX, sequential heavy workers.
- **Enhanced**: >= ~16 GiB RAM, >= 4 logical threads, >= 6 GiB available RAM. Allows warmer model lifecycle subject to future benchmarks.

## Exit Codes
- `0`: Audit completed and basic compatibility requirements passed.
- `1`: Audit completed, but a blocking compatibility problem was detected.
- `2`: Audit could not complete due to an execution, argument, or report-generation error.

## Report Location & Privacy
Reports are saved locally under `data/diagnostics/` as timestamped `.json` and `.txt` files (`hardware_report_YYYYMMDD_HHMMSS.json` / `.txt`).
- Local `C:\Users\<username>\` paths are automatically redacted to `C:\Users\<user>\`.
- No network requests, audio recording, or system modifications are performed.
- Generated reports are excluded from Git via `.gitignore`.

## Known Limitations
- Without `psutil`, CPU utilization percentages in the baseline are reported as `None`.
- `Win32_VideoController.AdapterRAM` is a 32-bit field in WMI and caps reported VRAM at 4095 MiB for GPUs with >4 GiB VRAM.
- Audio device enumeration does not test microphone recording or speaker playback (`manual_verification_required`).
