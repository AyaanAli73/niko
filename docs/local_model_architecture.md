# JARVIS Lite — Local Model Architecture (Phase 05, Part 5.2)

## 1. Hybrid Intelligence Layering
JARVIS Lite implements a two-tier CPU-first architecture in `jarvis_lite/brain/`:
1. **Deterministic Fast Path (Part 5.1, Primary)**:
   - `BrainRouter` evaluates all clear English, Hindi, and Hinglish commands, safety guards (negation, ambiguity, literal payloads), and legacy commands synchronously with **zero** model loading.
2. **Managed Local LLM Provider (Part 5.2, Lazy Fallback / Preview-Only)**:
   - Wired via [`create_planner_provider`](file:///d:/ai%20bot/jarvis_lite/brain/planner.py) and [`LlamaCppLocalProvider`](file:///d:/ai%20bot/jarvis_lite/brain/model_provider.py).
   - Stays strictly `DISABLED` or `UNLOADED` at startup (`lazy_load = true`).
   - Operates strictly in `model_preview_only = true` (`tool_execution_performed = false`, `tool_proposal = None`). Autonomous action execution from model output remains forbidden until validated catalog routing in future parts.

## 2. Subsystem Modules (`jarvis_lite/brain/local_model/`)
- `models.py` / `errors.py`: Typed `ModelManifest`, `LocalAssetReceipt`, `InferenceRequest`, `InferenceResult`, `ModelLifecycleState`, and canonical error codes.
- `manifest.py`: Strict validation of `models/manifest.example.json` (HTTPS source enforcement, SHA-256 hex digests, path-containment rules).
- `integrity.py`: Non-following `os.lstat` / reparse-guard checks, GGUF magic header (`GGUF` v2/v3) checks, streaming 1 MiB SHA-256 verification, and `.part` blocking.
- `asset_manager.py`: Disk budget preflight, approved CDN redirect verification, ZIP-slip / symlink extraction guard, and offline import.
- `compatibility.py` & `resource_policy.py`: Instruction-set (`SSE4.2`/`AVX`/`AVX2`) validation, resource budget admission (`local_llm`), single heavy-worker exclusion, and bounded CPU thread/context selection.
- `runtime_discovery.py` & `launch_config.py`: Locates `llama-server.exe`, validates CLI flags via `--help`, allocates an ephemeral loopback port (`127.0.0.1`) and 32-byte per-session `api-key`, forces `--no-webui --offline --n-gpu-layers 0`, and sanitizes subprocess environment variables.
- `process_manager.py` & `server_manager.py`: Launches `llama-server.exe` (`shell=False`, Win32 `WindowsJobObject` kill-on-close & memory cap), verifies PID/creation-time/loopback socket ownership, and cleans up reliably on unload or application shutdown.
- `local_client.py`: Standard-library `http.client` loopback-only client (`/health`, `/v1/models`, `/tokenize`, `/v1/chat/completions`) blocking redirects and oversized responses.
- `prompt_builder.py`, `token_budget.py`, `response_parser.py`, `cancellation.py`, `lifecycle.py`, `diagnostics.py`, `inference_service.py`: Role-separated message construction (avoiding manual `<|im_start|>` injection), UTF-8 multi-script token budgeting, native `tool_calls` rejection, cooperative cancellation, idle unloading, and prompt-free operational logging.
