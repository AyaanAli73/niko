# Local AI Model & Runtime Licensing Reference

All local inference assets used by Phase 05 Part 5.2 are open-source and locally auditable.

| Component | Identifier / Version | Source Origin | License | Verification Notes |
|---|---|---|---|---|
| **Language Model** | `Qwen/Qwen2.5-0.5B-Instruct-GGUF` (`qwen2.5-0.5b-instruct-q4_k_m.gguf`) | Hugging Face (`rev 9217f5db79a29953eb74d5343926648285ec7e67`) | **Apache-2.0** | Stored locally at `models/licenses/Qwen2.5-0.5B-Instruct-LICENSE.txt` upon setup; SHA-256 `74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db`. |
| **Inference Engine** | `ggml-org/llama.cpp` (`b13171`, `llama-b13171-bin-win-cpu-x64.zip`) | GitHub Releases | **MIT** | Standalone CPU x64 runtime extracted into `runtimes/llama_cpp/`; archive SHA-256 `5d91f747a77f5418ba825ec7f6b7a51c31fdbada720a51ad6ba3c3982525fbef`. |
| **JARVIS Lite Wrapper** | `jarvis_lite/brain/local_model/*` | Workspace repository | Project license | Zero paid cloud AI dependencies; zero proprietary SDKs. |
| **Speech Recognition Model** | `ggerganov/whisper.cpp` (`ggml-tiny.bin` multilingual) | Hugging Face (`main`) | **MIT** | Stored locally at `models/licenses/whisper-cpp-LICENSE.txt`; SHA-256 `be07e048e1e599ad46341c8d2a135645097a538221678b7acdd1b1919c6e1b21` (`77,691,713` bytes). |
| **Speech Runtime Engine** | `ggml-org/whisper.cpp` (`b5907`, `whisper-bin-x64.zip`) | GitHub Releases | **MIT** | Standalone CPU x64 `whisper-cli.exe` + 15 DLLs extracted into `runtimes/whisper_cpp/`; archive SHA-256 `ecca07b277d943e9b9f4712856a144b857271a6b333104e511e1988e80db582b` (`9,168,428` bytes). |
| **Optional Vosk Models (Not Installed)** | `vosk-model-small-{hi-0.22,en-us-0.15,en-in-0.4}` | `alphacephei.com/vosk/models` | **Apache-2.0** | Manifest in `models/stt/vosk/manifest.example.json`; upstream omits SHA-256 (`published_sha256: null`), so manual approval + local fingerprint required. |
| **Optional Wake Word (`openWakeWord`)** | Code (`openwakeword==0.6.0`), Feature Extractors (`melspectrogram.onnx`, `embedding_model.onnx`), Pretrained Wake (`hey_jarvis_v0.1.onnx`) | `github.com/dscripka/openWakeWord` | **Code/Features: Apache-2.0**; **Pretrained model: CC BY-NC-SA 4.0** | Manifest in `models/wakeword/manifest.example.json`; non-commercial pretrained model kept optional and excluded from commercial bundles. |
| **Neural TTS Model (Not Installed)** | `onnx-community/Kokoro-82M-v1.0-ONNX` (`onnx/model_quantized.onnx` + `bm_george.bin` + `hm_omega.bin`) | `hexgrad/Kokoro-82M` / Hugging Face (`main`) | **Apache-2.0** (model); **GPL-3.0-or-later** (optional `phonemizer`/`espeak-ng`) | Manifest in `models/tts/kokoro/manifest.example.json`; separate licenses maintained for phonemizer vs model weights. |
