# JARVIS Lite — Intelligence Benchmarking & Resource Monitoring (`Part 5.5`)

## 1. Benchmark Architecture (`latency_benchmark.py`, `resource_monitor.py`)
Benchmarks separate deterministic rule routing from local `Qwen2.5-0.5B-Instruct (Q4_K_M GGUF)` + `llama-server.exe` CPU inference:
- **Deterministic Router (`benchmark_deterministic_router`)**: Measures `cold_init_ms`, warm routing `median_ms`, `p95_ms`, `max_ms`, throughput (`commands/s`), numeric parsing, alias resolution, and process RSS delta against the advisory `p95 <= 20 ms` target.
- **CPU Profile Comparison (`benchmark_model_profile`)**: Evaluates `ultra_lite` (`2` threads, `512` ctx, `96` out), `balanced` (`2` threads, `1024` ctx, `128` out), and `enhanced` (`4` threads, `2048` ctx, `256` out), keeping `gpu_layers = 0` and `parallel_slots = 1`. Automatically skips `enhanced` when free host RAM is below `2048 MiB`.
- **Resource Sampling (`ResourceSampler`)**: Uses `psutil` at `0.20–0.25s` intervals across main Python and owned child `llama-server.exe` PIDs. *Note: Sampled peak RSS reflects periodic polling intervals rather than instantaneous kernel peaks.*

## 2. Resource Protection Invariants
- Strictly one active heavy inference worker (`max_heavy_workers = 1`).
- Bounded scopes (`--quick`, `--standard`, `--full`) with cooperative `threading.Event` cancellation and post-run `svc.unload()` teardown verification.
- Zero model downloads, zero CUDA requirements, and zero paid external APIs.

## 3. Commands
```powershell
.\.venv\Scripts\python.exe -m scripts.benchmark_intelligence --profile balanced --quick
.\.venv\Scripts\python.exe -m scripts.benchmark_intelligence --profile compare --quick --real-model --save-report --json
```
