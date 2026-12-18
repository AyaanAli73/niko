# JARVIS Lite — Local Model & Runtime Setup Guide (Phase 05, Part 5.2)

This guide explains how JARVIS Lite provisions and verifies the offline **Qwen2.5-0.5B-Instruct (Q4_K_M GGUF)** model and the standalone **llama.cpp** Windows CPU runtime (`b13171`).

## 1. Design Principles
- **Offline-first & CPU-first**: Runs via prebuilt `win-cpu-x64` native binaries (`gpu_layers = 0`), requiring no dedicated GPU, CUDA, PyTorch, or paid APIs.
- **Explicit Consent Before Large Downloads**: Neither startup (`jarvis`), nor `doctor`, nor tests download ~493 MiB automatically. Downloads occur only when running `prepare_local_model --download`.
- **Cryptographic Provenance**: All downloaded or offline-imported assets are checked against exact byte lengths and SHA-256 digests pinned in [`models/manifest.example.json`](file:///d:/ai%20bot/models/manifest.example.json).

## 2. Inspect Storage & Readiness (No Download / No Load)
Run the read-only preflight check:

```powershell
.\.venv\Scripts\python.exe -m scripts.prepare_local_model --plan --json
.\.venv\Scripts\python.exe -m scripts.inspect_local_model --json
```

## 3. Online Provisioning (Authorized Download)
To download the verified GGUF model, license text, and Windows CPU runtime ZIP cleanly into `models/llm/`, `models/licenses/`, and `runtimes/llama_cpp/`:

```powershell
.\.venv\Scripts\python.exe -m scripts.prepare_local_model --download --json
```

What gets verified and created:
- Model file: `models/llm/qwen2.5-0.5b-instruct-q4_k_m.gguf` (`491,400,032` bytes, SHA-256 `74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db`)
- License file: `models/licenses/Qwen2.5-0.5B-Instruct-LICENSE.txt`
- Runtime archive: `llama-b13171-bin-win-cpu-x64.zip` (`25,741,203` bytes, SHA-256 `5d91f747a77f5418ba825ec7f6b7a51c31fdbada720a51ad6ba3c3982525fbef`) extracted safely into `runtimes/llama_cpp/`
- Local verification receipt: `models/manifest.local.json` (git-ignored)

## 4. Offline Provisioning (`--offline-import`)
If you already copied verified files onto an offline Windows machine:

```powershell
.\.venv\Scripts\python.exe -m scripts.prepare_local_model --offline-import `
  --model-file C:\path\to\qwen2.5-0.5b-instruct-q4_k_m.gguf `
  --runtime-zip C:\path\to\llama-b13171-bin-win-cpu-x64.zip
```

## 5. Verification & Lifecycle Commands
- Verify hashes: `.\.venv\Scripts\python.exe -m scripts.prepare_local_model --verify --json`
- CLI status (never loads weights): `.\.venv\Scripts\python.exe -m jarvis_lite --command "model status" --json`
- Explicit load / preview / unload (when `[ai].enabled = true`):
  - `model load`
  - `model test`
  - `model unload` (or `local ai band karo`)
  - `--command "explain CPU" --model-preview --json`
- Run full Phase 05 evaluation / benchmarks without extra dependencies:
  - `.\.venv\Scripts\python.exe -m scripts.validate_command_corpus --all --coverage`
  - `.\.venv\Scripts\python.exe -m scripts.evaluate_planner --mode compare --split holdout --real-model --save-report`
  - `.\.venv\Scripts\python.exe -m scripts.intelligence_quality_gate --full --real-model --save-report`
