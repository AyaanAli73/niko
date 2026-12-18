# Optional Vosk Small Model Setup & Python 3.14 Compatibility (Phase 06, Part 6.5)

## 1. Optionality & Mandatory Whisper Path
- Core offline speech recognition works completely with multilingual Whisper Tiny (`ggml-tiny.bin` + standalone CPU `whisper-cli.exe`).
- Vosk is an **optional, single-language fallback** (`vosk_hi`, `vosk_en_us`, `vosk_en_in`) for setups where Whisper CPU latency is too slow and single-language grammar/accuracy fits the workflow.
- **Language Warning**: Vosk Hindi (`vosk-model-small-hi-0.22`) and Vosk English (`vosk-model-small-en-us-0.15` / `vosk-model-small-en-in-0.4`) are **NOT** Hinglish code-switching models. Keep `whisper_cpp` as the default provider for bilingual/Hinglish speech.

## 2. Python 3.14.4 Compatibility Inspection
- Inspected inside `.venv` (`Python 3.14.4` Windows x64) using:
  ```powershell
  .\.venv\Scripts\python.exe -m pip install --dry-run --only-binary=:all: --no-cache-dir vosk==0.3.45
  ```
- Result: `vosk-0.3.45-py3-none-win_amd64.whl` exists, but strict wheel-only resolution stops on transitive dependency `srt` (`versions: none` for binary wheels — source tarball only on PyPI).
- Optional dependency file: [voice-vosk.txt](file:///d:/ai%20bot/requirements/voice-vosk.txt).

## 3. Approved Small Models (`models/stt/vosk/manifest.example.json`)
- `vosk-model-small-hi-0.22` (~42 MB zip, Apache-2.0) — Hindi (`hi`)
- `vosk-model-small-en-us-0.15` (~40 MB zip, Apache-2.0) — US English (`en-us`)
- `vosk-model-small-en-in-0.4` (~36 MB zip, Apache-2.0) — Indian English (`en-in`)
- **Provenance Notice**: Upstream Vosk model listings do not publish independent SHA-256 digests (`published_sha256: null`). Explicit manual approval (`--approve-unhashed`) and local directory fingerprinting (`models/stt/vosk/manifest.local.json`) are required before activation.

## 4. Inspection & Offline Import Commands
```powershell
.\.venv\Scripts\python.exe -m scripts.prepare_vosk_model --plan --model vosk-model-small-hi-0.22
.\.venv\Scripts\python.exe -m scripts.prepare_vosk_model --offline-import C:\path\to\vosk-model-small-hi-0.22.zip --approve-unhashed
.\.venv\Scripts\python.exe -m scripts.prepare_vosk_model --verify --model vosk-model-small-hi-0.22
```
