# Phase 05, Part 5.2 — Qwen2.5-0.5B-Instruct GGUF & llama.cpp CPU Integration

**Task ID:** `JARVIS-P05-002`
**Status:** Implemented and operationally verified on Windows 11 x64 CPU (`AVX2`).

## 1. Delivered Modules & Capabilities
- **Local Model Package (`jarvis_lite/brain/local_model/`)**:
  - `models.py`, `errors.py`: Typed `ModelManifest`, `LocalAssetReceipt`, `AssetVerificationReport`, `CpuCompatibilityReport`, `RuntimeInspection`, `CpuProfileSettings`, `InferenceRequest`, `InferenceResult`, `ModelLifecycleState`, `GenerationMode`, and standardized `MODEL_*` error codes.
  - `manifest.py`: Validates pinned `models/manifest.example.json` (official HTTPS URLs, 64-hex SHA-256 digests, commit SHA pinning, relative-path confinement, forbidden keys).
  - `integrity.py`: Uses non-following `os.lstat` / `reparse_guard.py`, streaming 1 MiB SHA-256 hashing, GGUF magic header (`GGUF` v2/v3) checks, and `.part`/`.tmp` blocking.
  - `asset_manager.py`: Performs disk space preflight, safe HTTPS CDN download (`huggingface.co`, `*.cdn.hf.co`, `*.xethub.hf.co`, `github.com`, `*.githubusercontent.com`), ZIP-slip/symlink protection, offline import, and local receipt creation (`models/manifest.local.json`).
  - `compatibility.py` & `resource_policy.py`: Evaluates x64/SSE4.2/AVX/AVX2 hardware compatibility, `ResourceBudgetManager("local_llm")`, single heavy-worker lock exclusion, and CPU-profile thread/context caps.
  - `runtime_discovery.py` & `launch_config.py`: Discovers `runtimes/llama_cpp/llama-server.exe`, verifies `--help` CLI flags, binds ephemeral `127.0.0.1` ports, generates per-session `api-key`, forces `--no-webui --offline --n-gpu-layers 0`, and excludes unrelated env vars.
  - `process_manager.py` & `server_manager.py`: Launches `llama-server.exe` (`shell=False`) inside a Win32 `WindowsJobObject` (kill-on-close + memory cap), verifies PID/creation-time/loopback socket ownership, and cleans up cleanly on unload/shutdown.
  - `local_client.py`: Standard-library `http.client` client exclusively targeting `127.0.0.1` (`/health`, `/v1/models`, `/tokenize`, `/v1/chat/completions`), blocking redirects and oversized payloads.
  - `prompt_builder.py`, `token_budget.py`, `response_parser.py`, `cancellation.py`, `lifecycle.py`, `diagnostics.py`, `inference_service.py`: Role-separated prompt messages, Devanagari/Latin UTF-8 token budgeting, `tool_calls` rejection, cooperative cancellation, idle timer unloading, and prompt-free logging.
- **Hybrid Integration**:
  - `jarvis_lite/brain/model_provider.py` (`LlamaCppLocalProvider`) & `jarvis_lite/brain/planner.py` (`create_planner_provider`) wired into `BrainRouter`.
  - Trusted lifecycle commands (`model status`, `model load`, `model unload`, `local ai band karo`, `model test`) in `jarvis_lite/commands/handlers/model_commands.py`.
  - `--model-preview` preview-only CLI flag in `jarvis_lite/interface/cli.py`.
  - Clean `planner_provider.shutdown()` during `JarvisApplication.shutdown()`.
  - Non-loading `local_ai` evaluation in `jarvis_lite/core/health.py` (`doctor`).
- **Diagnostics, Preparation, Smoke, Benchmark & Gate Scripts**:
  - `scripts/inspect_local_model.py`, `scripts/prepare_local_model.py`, `scripts/local_model_smoke_test.py`, `scripts/benchmark_local_model.py`, `scripts/local_model_quality_gate.py`.

## 2. Real Host Verification Summary (Windows 11 x64, i5-12450HX, AVX2)
- **Verified Model**: `qwen2.5-0.5b-instruct-q4_k_m.gguf` (`491,400,032` bytes, SHA-256 `74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db`).
- **Verified Runtime**: `llama-b13171-bin-win-cpu-x64.zip` (`25,741,203` bytes, SHA-256 `5d91f747a77f5418ba825ec7f6b7a51c31fdbada720a51ad6ba3c3982525fbef`), extracting `llama-server.exe` (`8f3d4c00...`) + 29 DLLs cleanly.
- **Controlled Real Smoke Test (`scripts.local_model_smoke_test --json`)**: `PASSED` across `pre_load_state=UNLOADED`, `load_model` (`688.31 ms`, `495.88 MiB` initial RSS), `deterministic_bypass` (`open`/`volume` bypassed LLM cleanly), EN preview (`958.38 ms`, `58.44 tok/s`), HI preview (`2028.82 ms`, `58.40 tok/s`), Hinglish preview (`394.94 ms`, `57.37 tok/s`), `post_inference_status=READY`, and `unload_and_orphan_check` (`leftover_pids=[]`).
- **3-Iteration CPU Benchmark (`scripts.benchmark_local_model --iterations 3`)**: `cold_start_ms=710.86`, `avg_latency_ms=898.54` (`min=312.46`, `max=1211.66`), `avg_tokens_per_sec=56.81`, `peak_server_rss_mb=506.81`, `leftover_processes=0`.
- **Quality Gate (`scripts.local_model_quality_gate --full`)**: `PASS` (`15/15`, `fail=0`, `pending=0`).
