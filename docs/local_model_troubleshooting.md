# JARVIS Lite — Local Model Troubleshooting Guide

## Common Errors & Remediation

| Error Code | Cause | Resolution |
|---|---|---|
| `MODEL_DISABLED` | `[ai].enabled = false` (default safe state). | Enable `[ai].enabled = true` in `config/config.local.toml` only when local inference is desired. |
| `MODEL_ASSET_MISSING` / `MODEL_RUNTIME_MISSING` | GGUF model or `runtimes/llama_cpp/llama-server.exe` is not installed yet. | Run `.\.venv\Scripts\python.exe -m scripts.prepare_local_model --plan` and then `--download` or `--offline-import`. |
| `MODEL_HASH_MISMATCH` | File size, GGUF header, or SHA-256 does not match `models/manifest.example.json`. | Re-download or re-import the exact pinned file version; partial `.part` files are automatically rejected. |
| `MODEL_RUNTIME_DLL_MISSING` | Windows DLL dependency missing or blocked when probing `llama-server.exe --help`. | Re-extract the complete official `llama-b13171-bin-win-cpu-x64.zip` archive into `runtimes/llama_cpp/`. |
| `MODEL_RUNTIME_INCOMPATIBLE` | CPU lacks required instruction set (e.g., AVX2/AVX/SSE4.2) or `gpu_layers != 0`. | Check `.\.venv\Scripts\python.exe -m scripts.inspect_local_model --hardware`. |
| `MODEL_RESOURCE_INSUFFICIENT` | Available RAM is below hard safety reserve or another heavy worker is active. | Close heavy background apps or switch `[performance].profile = "low_spec"` (`threads=2, ctx=1024`). |
| `CONTEXT_LIMIT_EXCEEDED` | Input prompt + output reservation exceeds `context_tokens`. | Shorten the prompt; JARVIS refuses silent truncation to protect semantics. |
| `MODEL_GENERATION_TIMEOUT` | CPU generation exceeded `generation_timeout_seconds`. | Reduce `maximum_output_tokens` or increase timeout modestly in `config/config.local.toml`. |
| `MODEL_UNSAFE_ARCHIVE_ENTRY` / `MODEL_INVALID_DOWNLOAD_SOURCE` | Attempted non-HTTPS download, unapproved redirect host, or unsafe ZIP entry. | Only official pinned HTTPS origins (`huggingface.co`, `github.com`, and official LFS/CDN hosts) are allowed. |
| `AI_ROUTE_RESTRICTED` / `DISABLED_UNRELIABLE` | Domain or locale disabled in `[ai.evaluation].disabled_model_routes` due to low reliability. | Keep deterministic fast-path commands enabled; re-evaluate with `scripts.evaluate_planner` before re-enabling. |
| `EVAL_PART_5_4_MISSING` (`NOT_IMPLEMENTED`) | Multi-turn context/reference resolution (Part 5.4) has not been implemented yet. | Single-turn clarification & confirmation work; multi-turn cases report `BLOCKED` honestly until Part 5.4 is implemented. |
