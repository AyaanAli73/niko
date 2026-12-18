# Offline Neural Text-to-Speech Setup (Phase 07, Part 7.1)

## 1. Python 3.14.4 Compatibility & Architecture Decision
- **Compatibility Finding**: Upstream `kokoro-onnx 0.6.1` declares `requires-python = ">=3.10,<3.14"`, excluding Python `3.14.4` (and downgrading via `pip` pulls legacy `0.4.7` with `phonemizer-fork`/`csvw`/`rdflib`).
- **JARVIS Lite Decision**: Do **not** install a second Python interpreter or use `--ignore-requires-python`. Instead, Part 7.1 implements a **Direct CPU ONNX Runtime Adapter** (`DirectKokoroOnnxSession` targeting `onnx-community/Kokoro-82M-v1.0-ONNX` `onnx/model_quantized.onnx`, ~92.4 MB) paired with Python 3.14-compatible optional dependencies (`onnxruntime==1.32.0`, `numpy==2.5.5`, `phonemizer==3.6.0`, `espeakng-loader==0.2.4` in `requirements/voice-tts.txt`), while preserving zero-dependency Windows SAPI English fallback (`comtypes`) and text-only fallback.

## 2. Optional Dependencies (Install Only With Explicit Approval)
```powershell
.\.venv\Scripts\python.exe -m pip install --only-binary=:all: --no-cache-dir -r requirements\voice-tts.txt
```
- GPU packages (`onnxruntime-gpu`, PyTorch, TensorFlow) and cloud TTS services (`edge-tts`) remain prohibited.

## 3. Model Manifest, Default Voices & Offline Import
- Pinned manifest: `models/tts/kokoro/manifest.example.json` (`Apache-2.0` model; separate `GPL-3.0-or-later` notice for optional `phonemizer`/`espeak-ng`).
- Initial recommended voices: `bm_george` (British English Male, `en-gb`) and `hm_omega` (Hindi Male, `hi`).
- Check storage plan before downloading (~93.4 MB total with default voices):
```powershell
.\.venv\Scripts\python.exe -m scripts.prepare_tts_model --plan
.\.venv\Scripts\python.exe -m scripts.prepare_tts_model --download --approve-digest
.\.venv\Scripts\python.exe -m scripts.prepare_tts_model --verify
```
- Manual offline import from an approved local directory:
```powershell
.\.venv\Scripts\python.exe -m scripts.prepare_tts_model --offline-import C:\path\to\kokoro_dir --approve-digest
```
