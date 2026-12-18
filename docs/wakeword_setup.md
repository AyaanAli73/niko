# Optional Hey Jarvis Wake-Word Setup & Licensing (Phase 06, Part 6.5)

## 1. Optionality & Python 3.14 Wheel Status
- **Default Activation Mode**: Push-to-Talk (`[voice.capture].push_to_talk = true`, `[voice.wakeword].enabled = false`).
- **Dry-Run Wheel Inspection** (`Python 3.14.4` Windows x64):
  ```powershell
  .\.venv\Scripts\python.exe -m pip install --dry-run --only-binary=:all: --no-cache-dir openwakeword onnxruntime
  ```
  Resolves clean Windows x64 wheels (`openwakeword==0.6.0`, `onnxruntime==1.32.0`, `numpy==2.5.5`, `scipy==1.18.1`, `scikit-learn==1.10.0`, `requests==2.34.2`). GPU (`onnxruntime-gpu`) and TensorFlow are prohibited.
- Optional requirements: [voice-wakeword.txt](file:///d:/ai%20bot/requirements/voice-wakeword.txt).

## 2. Assets & Separate Licensing Notice
Pinned in `models/wakeword/manifest.example.json`:
- `hey_jarvis_v0.1.onnx` — License: **`CC BY-NC-SA 4.0`** (non-commercial pretrained wake model; keep optional and excluded from commercial bundles).
- `melspectrogram.onnx` — License: `Apache-2.0`.
- `embedding_model.onnx` — License: `Apache-2.0`.
- `openWakeWord` library code — License: `Apache-2.0`.

## 3. Inspection & Offline Import Commands
```powershell
.\.venv\Scripts\python.exe -m scripts.inspect_wakeword --status --assets --policies
.\.venv\Scripts\python.exe -m scripts.prepare_wakeword --plan
.\.venv\Scripts\python.exe -m scripts.prepare_wakeword --offline-import C:\path\to\onnx_dir --approve-noncommercial
.\.venv\Scripts\python.exe -m scripts.prepare_wakeword --verify
```
