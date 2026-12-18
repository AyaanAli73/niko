"""Controlled AI Planner smoke test (non-executing default + opt-in Notepad ToolExecutor test)."""

from __future__ import annotations

import argparse
import json
import sys
import threading
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from jarvis_lite.brain.local_model.inference_service import LocalModelService  # noqa: E402
from jarvis_lite.brain.planning import StructuredPlannerOrchestrator  # noqa: E402
from jarvis_lite.brain.planning.catalog_selector import CandidateSelector  # noqa: E402
from jarvis_lite.brain.planning.execution_bridge import AIExecutionBridge  # noqa: E402
from jarvis_lite.brain.planning.proposal_validator import ProposalValidator  # noqa: E402
from jarvis_lite.brain.planning.structured_generation import probe_structured_generation  # noqa: E402
from jarvis_lite.brain.router import BrainRouter  # noqa: E402
from jarvis_lite.commands.handlers import register_builtin_commands  # noqa: E402
from jarvis_lite.commands.registry import CommandRegistry  # noqa: E402
from jarvis_lite.config.manager import ConfigurationManager  # noqa: E402
from jarvis_lite.config.paths import resolve_project_root  # noqa: E402
from jarvis_lite.tools.catalog import register_builtin_tools  # noqa: E402
from jarvis_lite.tools.executor import ToolExecutor  # noqa: E402
from jarvis_lite.tools.registry import ToolRegistry  # noqa: E402


def run_planner_smoke(*, execute_real_action: bool = False) -> dict[str, Any]:
    root = resolve_project_root()
    cm = ConfigurationManager(project_root=root)
    overrides = {"ai": {"enabled": True, "planner": {"enabled": True, "execution_mode": "confirm_each_action" if execute_real_action else "preview_only"}}}
    snap = cm.load(runtime_overrides=overrides)
    cfg = snap.config

    svc = LocalModelService(config=cfg, project_root=root, effective_profile=snap.effective_profile)
    st = svc.inspect_status(verify_assets=False)
    if not st["flags"]["AVAILABLE"]:
        return {
            "status": "SKIPPED_ASSETS_MISSING",
            "reason": "Verified model/runtime assets missing locally.",
        }

    treg = ToolRegistry()
    register_builtin_tools(treg, finalize=True)
    creg = CommandRegistry()
    register_builtin_commands(creg)
    router = BrainRouter(tool_registry=treg, command_registry=creg, config=cfg, project_root=root, effective_profile=snap.effective_profile)
    orch = StructuredPlannerOrchestrator(tool_registry=treg, config=cfg, model_service=svc, alias_resolver=router.alias_resolver)
    validator = ProposalValidator(tool_registry=treg, config=cfg, alias_resolver=router.alias_resolver)
    selector = CandidateSelector(tool_registry=treg, config=cfg, alias_resolver=router.alias_resolver)

    steps: list[dict[str, Any]] = []
    try:
        # 1. Constrained capability probe
        probe = probe_structured_generation(svc, runtime_version="b13171")
        steps.append({"step": "capability_probe", "ok": probe.structured_generation_supported, "format": probe.supported_format})

        # 2. Fast deterministic rules bypass LLM
        fast = router.route("Chrome kholo", allow_planner_fallback=False)
        steps.append({"step": "deterministic_bypass", "ok": fast.route_type.value == "DETERMINISTIC_RULE"})

        # 3. Genuine model proposals across unseen paraphrases (never execute in default mode)
        for label, prompt_txt in (
            ("app_paraphrase", "I need my calculator app right now"),
            ("audio_paraphrase", "Awaaz thodi kam chahiye"),
            ("clarification_case", "Woh cheez kholo"),
            ("answer_case", "What is Python?"),
        ):
            res = orch.plan_request(
                user_text=prompt_txt,
                request_id=f"smoke-{label}",
                session_id="smoke-sess",
                allow_execution_queueing=False,
                require_planner_enabled=False,
            )
            steps.append(
                {
                    "step": f"qwen_{label}",
                    "ok": bool(res.get("ok")) and not res.get("tool_execution_performed"),
                    "proposal": res.get("proposal"),
                    "error_code": res.get("error_code"),
                    "inference_ms": (res.get("generation") or {}).get("inference_duration_ms"),
                }
            )

        # 4. Reject fabricated tool ID and malformed JSON cleanly
        _c, snap_cat = selector.select_candidates(user_text="Open Notepad", request_id="smoke-rej")
        rej_tool = validator.validate_raw_proposal(
            raw_text='{"schema_version":1,"kind":"action","tool_id":"unknown.tool","arguments":{}}',
            user_text="Open Notepad",
            catalog_snapshot=snap_cat,
            request_id="smoke-rej",
        )
        steps.append({"step": "reject_unknown_tool", "ok": (not rej_tool.valid) and rej_tool.error_code == "AI_TOOL_UNKNOWN"})

        rej_json = validator.validate_raw_proposal(
            raw_text='Here is JSON: {"schema_version":1',
            user_text="Open Notepad",
            catalog_snapshot=snap_cat,
            request_id="smoke-rej",
        )
        steps.append({"step": "reject_malformed_json", "ok": (not rej_json.valid) and rej_json.error_code == "AI_JSON_INVALID"})

        # 5. Pre-cancelled request check
        ev = threading.Event()
        ev.set()
        cancel_res = orch.plan_request(
            user_text="I need Notepad",
            request_id="smoke-cancel",
            session_id="smoke-sess",
            cancellation_token=ev,
        )
        steps.append({"step": "cancellation", "ok": cancel_res.get("error_code") == "AI_EXECUTION_CANCELLED" and not cancel_res.get("tool_execution_performed")})

        # 6. Opt-in confirmed real ToolExecutor action (only if explicitly authorized)
        if execute_real_action:
            q_res = orch.plan_request(
                user_text="I need my notepad app right now.",
                request_id="smoke-real-notepad",
                session_id="smoke-real-sess",
                allow_execution_queueing=True,
                require_planner_enabled=True,
            )
            pending = q_res.get("pending_proposal")
            if pending and (q_res.get("proposal") or {}).get("tool_id") == "apps.open":
                texec = ToolExecutor(treg)
                bridge = AIExecutionBridge(tool_executor=texec, authorization_manager=orch.authorization_manager)
                _p, act_res = bridge.execute_confirmed_proposal(
                    proposal_id=pending["proposal_id"],
                    session_id="smoke-real-sess",
                    config_snapshot=snap,
                )
                steps.append(
                    {
                        "step": "confirmed_real_execution",
                        "ok": act_res.status.value == "ok",
                        "tool_id": act_res.tool_id,
                        "outcome": act_res.outcome.value,
                        "observed_state": act_res.observed_state,
                    }
                )
            else:
                steps.append({"step": "confirmed_real_execution", "ok": False, "details": q_res})
    finally:
        ok_unload, err_unload = svc.unload()
        steps.append({"step": "model_cleanup", "ok": ok_unload, "error": err_unload})

    overall = all(s.get("ok") for s in steps if not str(s["step"]).startswith("qwen_"))
    return {
        "status": "PASSED" if overall else "FAILED",
        "execute_real_action": execute_real_action,
        "steps": steps,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run Part 5.3 AI Planner smoke verification.")
    parser.add_argument("--execute-real-action", action="store_true", help="Explicitly authorize opening Notepad via confirmed AIExecutionBridge.")
    parser.add_argument("--json", action="store_true", help="Output JSON.")
    args = parser.parse_args(argv)

    res = run_planner_smoke(execute_real_action=args.execute_real_action)
    print(json.dumps(res, indent=2, ensure_ascii=False))
    return 0 if res["status"] in {"PASSED", "SKIPPED_ASSETS_MISSING"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
