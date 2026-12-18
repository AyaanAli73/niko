# JARVIS Lite Dependency Matrix

| Dependency | Purpose | Required/Optional | Phase | Offline | CPU-Only | Native Binary | Status |
|---|---|---|---|---|---|---|---|
| `psutil` | CPU & memory metrics | Required (Runtime) | 01 | Yes | Yes | Wheel | Declared in `requirements/base.txt` |
| `pytest` | Automated testing | Optional (Dev) | 01 | Yes | Yes | No | Declared in `requirements/development.txt` |
| `ruff` | Linting & formatting | Optional (Dev) | 01 | Yes | Yes | Wheel | Declared in `requirements/development.txt` |
| `pywinauto` | Windows UIA | Planned | 02 | Yes | Yes | Wheel | Evaluated/deferred (native Win32 `ctypes` used) |
| `pyautogui` | Mouse/keyboard | Planned | 02 | Yes | Yes | No | Replaced by native Win32 `SendInput` (`ctypes`) |
| `pycaw` | Windows audio | Required (Runtime, `20260927`) | 02 | Yes | Yes | Wheel (`+ comtypes 1.5.0`) | Installed & declared in `requirements/base.txt` |
| `playwright` | Browser control | Required (Runtime, `1.66.0`) | 03 | Yes | Yes | Wheel (`+ greenlet 3.5.6`; installed Chrome/Edge) | Installed & declared in `requirements/base.txt` |
| `pypdf` | Offline PDF metadata & text extraction | Optional (`7.3.1`) | 04.4 | Yes | Yes | Pure-Python (`py3-none-any.whl`) | Declared in `requirements/documents.txt`; **not installed** in `.venv` (user opted out; Python 3.14 wheel verified via `--dry-run`) |
| `llama.cpp` | Local LLM CPU | Planned | 05 | Yes | Yes | Yes (standalone exe) | Planned |
| `whisper.cpp` | Offline STT | Required (Phase 06 runtime, `b5907`) | 06 | Yes | Yes | Standalone exe + 15 DLLs | Installed & verified (`runtimes/whisper_cpp/whisper-cli.exe` + `ggml-tiny.bin`) |
| `vosk` (`0.3.45`) | Optional single-lang STT fallback | Optional (`requirements/voice-vosk.txt`) | 06.5 | Yes | Yes | Win64 wheel (`srt` sdist only) | **Not installed** (`--only-binary=:all:` dry-run failed on transitive `srt`; Whisper remains default) |
| `openwakeword` + `onnxruntime` | Optional `Hey Jarvis` wake word | Optional (`requirements/voice-wakeword.txt`) | 06.5 | Yes | Yes | Python 3.14 `cp314` ONNX CPU wheels | **Not installed** (wheels verified via `--dry-run`; kept optional so Push-to-Talk default remains zero-overhead) |
| `kokoro` ONNX (Direct) | Neural TTS (`Kokoro-82M-v1.0-ONNX` quantized) | Optional (`requirements/voice-tts.txt`) | 07.1 | Yes | Yes | Python 3.14 `cp314` `onnxruntime==1.32.0`, `numpy==2.5.5`, `phonemizer==3.6.0`, `espeakng-loader==0.2.4` | **Not installed** (wheels verified via `--dry-run`; replaces `kokoro-onnx` `0.6.1` `<3.14` incompatibility via direct ONNX adapter) |
| `comtypes` SAPI | Offline Windows SAPI desktop fallback | Installed (`1.5.0`) | 07.1 | Yes | Yes | Built-in Windows COM | Installed & verified (`Microsoft David Desktop`, `Microsoft Zira Desktop` `en-US`; Hindi SAPI absent on host) |
| `pytesseract` | Local OCR | Planned | 08 | Yes | Yes | Tesseract | Planned |
| `pyinstaller` | Windows packaging | Planned | 12 | Yes | Yes | Wheel | Planned |
