"""Router latency and local model CPU-profile benchmarking."""

from __future__ import annotations

import statistics
import time
from dataclasses import replace
from pathlib import Path
from typing import Any

from jarvis_lite.brain.evaluation.models import CorpusRecord
from jarvis_lite.brain.evaluation.resource_monitor import (
    ResourceSampler,
    collect_host_resource_snapshot,
)
from jarvis_lite.brain.local_model.inference_service import LocalModelService
from jarvis_lite.brain.local_model.models import GenerationMode, InferenceRequest
from jarvis_lite.brain.router import BrainRouter
from jarvis_lite.commands.handlers import register_builtin_commands
from jarvis_lite.commands.registry import CommandRegistry
from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.tools.catalog import register_builtin_tools
from jarvis_lite.tools.registry import ToolRegistry

PROFILE_MATRIX: dict[str, dict[str, int]] = {
    "ultra_lite": {"threads": 2, "context_tokens": 512, "max_output_tokens": 96},
    "balanced": {"threads": 2, "context_tokens": 1024, "max_output_tokens": 128},
    "enhanced": {"threads": 4, "context_tokens": 2048, "max_output_tokens": 256},
}


def benchmark_deterministic_router(
    *,
    project_root: Path,
    records: list[CorpusRecord],
    iterations: int = 3,
) -> dict[str, Any]:
    """Measure BrainRouter cold init, warm median/p95/max, numeric/alias/throughput, and RSS."""
    snap = ConfigurationManager(project_root=project_root).load()
    treg = ToolRegistry()
    register_builtin_tools(treg, finalize=True)
    creg = CommandRegistry()
    register_builtin_commands(creg)

    host_before = collect_host_resource_snapshot(project_root)
    rss_before = float(host_before["process_rss_mb"] or 0.0)

    t0 = time.perf_counter()
    router = BrainRouter(
        tool_registry=treg,
        command_registry=creg,
        config=snap.config,
        project_root=project_root,
        effective_profile=snap.effective_profile,
    )
    cold_init_ms = round((time.perf_counter() - t0) * 1000.0, 3)

    sample_inputs = [r.input_text for r in records[:80]] or ["Chrome kholo", "Volume 40 kar do", "Open that thing"]
    # Warm-up pass
    for inp in sample_inputs[:5]:
        router.route(inp, allow_planner_fallback=False)

    latencies: list[float] = []
    num_latencies: list[float] = []
    alias_latencies: list[float] = []
    total_runs = 0
    t_all = time.perf_counter()
    for _ in range(max(1, iterations)):
        for inp in sample_inputs:
            ti = time.perf_counter()
            router.route(inp, allow_planner_fallback=False)
            latencies.append((time.perf_counter() - ti) * 1000.0)
            total_runs += 1

        tn = time.perf_counter()
        router._numbers.parse_number("chalis", integer_only=True)  # noqa: SLF001
        num_latencies.append((time.perf_counter() - tn) * 1000.0)

        ta = time.perf_counter()
        router.alias_resolver.resolve_application("chrome")
        alias_latencies.append((time.perf_counter() - ta) * 1000.0)

    total_sec = max(1e-6, time.perf_counter() - t_all)
    latencies.sort()
    p95_idx = min(len(latencies) - 1, int(0.95 * (len(latencies) - 1)))
    rss_after = float(collect_host_resource_snapshot(project_root)["process_rss_mb"] or 0.0)

    return {
        "cold_init_ms": cold_init_ms,
        "evaluated_routes": total_runs,
        "median_ms": round(statistics.median(latencies), 4),
        "p95_ms": round(latencies[p95_idx], 4),
        "max_ms": round(max(latencies), 4),
        "throughput_cmds_per_sec": round(total_runs / total_sec, 1),
        "numeric_parse_avg_ms": round(statistics.mean(num_latencies), 4),
        "alias_resolve_avg_ms": round(statistics.mean(alias_latencies), 4),
        "context_lookup_implemented": False,
        "router_rss_overhead_mb": round(max(0.0, rss_after - rss_before), 2),
        "advisory_p95_target_ms": snap.config.ai.evaluation.max_warm_rule_p95_ms,
        "advisory_p95_met": latencies[p95_idx] <= snap.config.ai.evaluation.max_warm_rule_p95_ms,
    }


def benchmark_model_profile(
    *,
    project_root: Path,
    profile_name: str = "balanced",
    iterations: int = 2,
    use_real_model: bool = False,
) -> dict[str, Any]:
    """Measure genuine Qwen2.5-0.5B + llama.cpp CPU profile performance if assets & flag enabled."""
    spec = PROFILE_MATRIX.get(profile_name, PROFILE_MATRIX["balanced"])
    mgr = ConfigurationManager(project_root=project_root)
    snap = mgr.load(runtime_overrides={"ai": {"enabled": True}})
    base_cfg = snap.config
    host_now = collect_host_resource_snapshot(project_root)

    if not use_real_model:
        return {
            "profile": profile_name,
            "settings": spec,
            "executed": False,
            "reason": "Real model execution not requested (pass --real-model to run CPU inference).",
            "host_snapshot": host_now,
        }

    # Refuse Enhanced profile automatically if available RAM is tight (< 2048 MiB)
    avail_mb = float(host_now.get("system_available_ram_mb") or 0.0)
    if profile_name == "enhanced" and avail_mb < 2048.0:
        return {
            "profile": profile_name,
            "settings": spec,
            "executed": False,
            "reason": f"Insufficient available RAM ({avail_mb} MiB < 2048 MiB) for enhanced profile evaluation.",
            "host_snapshot": host_now,
        }

    rt_mod = replace(
        base_cfg.ai.runtime,
        threads=spec["threads"],
        context_tokens=spec["context_tokens"],
    )
    gen_mod = replace(base_cfg.ai.generation, max_output_tokens=spec["max_output_tokens"])
    cfg_mod = replace(base_cfg, ai=replace(base_cfg.ai, runtime=rt_mod, generation=gen_mod))

    svc = LocalModelService(config=cfg_mod, project_root=project_root, effective_profile=profile_name)
    st = svc.inspect_status(verify_assets=False)
    if not st["flags"]["AVAILABLE"]:
        return {
            "profile": profile_name,
            "settings": spec,
            "executed": False,
            "reason": "Verified model/runtime assets not available on host.",
            "host_snapshot": host_now,
        }

    def _get_child_pid() -> int | None:
        pm = getattr(getattr(svc, "_server", None), "process_manager", None)
        owned = getattr(pm, "owned_process", None) if pm else None
        return getattr(owned, "pid", None)

    sampler = ResourceSampler(sample_interval_sec=0.2, child_pid_getter=_get_child_pid)
    sampler.start()
    cold_ms: float | None = None
    warm_latencies: list[float] = []
    tps_list: list[float] = []
    prompt_toks_list: list[int] = []
    comp_toks_list: list[int] = []
    timeouts = 0

    prompts = [
        "Please launch Notepad right now.",
        "Make the volume a bit lower.",
        "YouTube par Blender animation tutorials search karo.",
    ]
    try:
        load_res = svc.load()
        cold_ms = round(float(load_res.get("startup_duration_ms", 0.0) or getattr(svc, "_cold_start_ms", 0.0) or 0.0), 2)
        for it in range(max(1, iterations)):
            p_text = prompts[it % len(prompts)]
            req = InferenceRequest(
                request_id=f"bench-{profile_name}-{it}",
                input_text=p_text,
                generation_mode=GenerationMode.CHAT_PREVIEW,
            )
            res = svc.generate(req)
            if res.status == "TIMEOUT":
                timeouts += 1
            elif res.status == "OK":
                warm_latencies.append(round(float(res.inference_duration_ms), 2))
                if res.completion_tokens:
                    comp_toks_list.append(int(res.completion_tokens))
                    if res.inference_duration_ms > 0:
                        tps_list.append(round(res.completion_tokens / (res.inference_duration_ms / 1000.0), 2))
                if res.prompt_tokens:
                    prompt_toks_list.append(int(res.prompt_tokens))
    finally:
        unloaded, _ = svc.unload()
        mem_stats = sampler.stop()

    return {
        "profile": profile_name,
        "settings": spec,
        "executed": True,
        "cold_start_ms": cold_ms,
        "warm_avg_latency_ms": round(statistics.mean(warm_latencies), 2) if warm_latencies else None,
        "avg_prompt_tokens": round(statistics.mean(prompt_toks_list), 1) if prompt_toks_list else None,
        "avg_completion_tokens": round(statistics.mean(comp_toks_list), 1) if comp_toks_list else None,
        "avg_tokens_per_sec": round(statistics.mean(tps_list), 2) if tps_list else None,
        "timeout_count": timeouts,
        "unloaded_cleanly": bool(unloaded),
        "memory_observations": mem_stats,
    }
