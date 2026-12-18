"""Benchmark Part 9.1 job admission, state transition, ownership & emergency-stop latency."""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

from jarvis_lite.agent.controller import AgentController
from jarvis_lite.agent.models import AgentEventType
from jarvis_lite.agent.state import AgentState
from jarvis_lite.config.manager import ConfigurationManager


def run_benchmark(iterations: int = 30) -> dict[str, object]:
    cfg = ConfigurationManager().load().config
    ctrl = AgentController(config=cfg)

    admit_ms: list[float] = []
    trans_ms: list[float] = []
    estop_ms: list[float] = []

    for i in range(max(5, iterations)):
        t0 = time.perf_counter()
        job = ctrl.admit_job(
            request_id=f"req-b-{i}",
            session_id="bench",
            input_source="CLI_INTERACTIVE",
            original_request="status",
        )
        admit_ms.append((time.perf_counter() - t0) * 1000.0)

        t1 = time.perf_counter()
        ctrl.apply_event(
            job_id=job.job_id,
            job_generation=job.generation,
            event_type=AgentEventType.EXECUTION_STARTED,
            target_state=AgentState.EXECUTING,
        )
        trans_ms.append((time.perf_counter() - t1) * 1000.0)

        ctrl.apply_event(
            job_id=job.job_id,
            job_generation=job.generation,
            event_type=AgentEventType.EXECUTION_FINISHED,
            target_state=AgentState.VERIFYING,
        )
        ctrl.finalize_job(
            job_id=job.job_id,
            job_generation=job.generation,
            terminal_state=AgentState.COMPLETED,
        )

    for _ in range(10):
        st = ctrl.trigger_emergency_stop("bench")
        estop_ms.append(float(st["signaling_latency_ms"]))
        ctrl.reset_emergency_stop(explicit_approval=True)

    admit_ms.sort()
    trans_ms.sort()
    estop_ms.sort()
    p95_admit = round(admit_ms[int(0.95 * (len(admit_ms) - 1))], 3)
    p95_trans = round(trans_ms[int(0.95 * (len(trans_ms) - 1))], 3)
    p95_estop = round(estop_ms[int(0.95 * (len(estop_ms) - 1))], 3)

    return {
        "iterations": len(admit_ms),
        "admission_p95_ms": p95_admit,
        "transition_p95_ms": p95_trans,
        "emergency_stop_p95_ms": p95_estop,
        "within_advisory_targets": bool(p95_admit <= 10.0 and p95_trans <= 5.0 and p95_estop <= 50.0),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Benchmark Part 9.1 AgentController.")
    parser.add_argument("--iterations", type=int, default=30)
    parser.add_argument("--save-report", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    report = run_benchmark(iterations=args.iterations)
    if args.save_report:
        out_dir = Path(__file__).resolve().parents[1] / "logs" / "benchmarks"
        out_dir.mkdir(parents=True, exist_ok=True)
        out_file = out_dir / "part_9_1_agent_benchmark.json"
        out_file.write_text(json.dumps(report, indent=2), encoding="utf-8")
        report["report_path"] = str(out_file)

    print(
        json.dumps(report, indent=2)
        if args.json
        else f"Agent Benchmark: admit_p95={report['admission_p95_ms']}ms trans_p95={report['transition_p95_ms']}ms estop_p95={report['emergency_stop_p95_ms']}ms"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
