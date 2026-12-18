"""Tests for Part 5.1/5.2 hybrid routing: fast deterministic bypass, guards, and preview-only fallback."""

from __future__ import annotations

from jarvis_lite.brain.local_model.models import InferenceResult
from jarvis_lite.brain.model_provider import LlamaCppLocalProvider
from jarvis_lite.brain.models import RouteType, RoutingDecisionStatus
from jarvis_lite.brain.router import BrainRouter
from jarvis_lite.commands.handlers import register_builtin_commands
from jarvis_lite.commands.registry import CommandRegistry
from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.config.paths import resolve_project_root
from jarvis_lite.tools.catalog import register_builtin_tools
from jarvis_lite.tools.registry import ToolRegistry


class _SpyModelService:
    def __init__(self, *, available: bool = True, enabled: bool = True) -> None:
        self.generate_calls = 0
        self.load_calls = 0
        self._available = available
        self._enabled = enabled

    def inspect_status(self, *, verify_assets: bool = False):
        return {
            "state": "UNLOADED" if self._enabled else "DISABLED",
            "flags": {
                "IMPLEMENTED": True,
                "CONFIGURED": self._enabled,
                "AVAILABLE": self._available,
                "READY": False,
                "OPERATIONALLY_VERIFIED": False,
            },
        }

    def generate(self, req, *, allow_when_disabled: bool = False):
        self.generate_calls += 1
        return InferenceResult(
            request_id=req.request_id,
            model_id="qwen2_5_0_5b_instruct_q4_k_m",
            runtime_id="llama_cpp",
            status="OK",
            generated_text="Preview reply: RAM stores active programs while your PC is running.",
            completion_tokens=11,
            inference_duration_ms=42.0,
            tool_execution_performed=False,
            untrusted_preview=True,
        )

    def load(self, **_kwargs):
        self.load_calls += 1
        return {}

    def cancel(self, _req_id: str) -> bool:
        return False

    def unload(self):
        return True, None

    def shutdown(self):
        return True, None


def _build_router(*, enabled: bool = True, available: bool = True):
    root = resolve_project_root()
    cfg = ConfigurationManager(project_root=root).load(runtime_overrides={"ai": {"enabled": enabled}}).config
    treg = ToolRegistry()
    register_builtin_tools(treg, finalize=True)
    creg = CommandRegistry()
    register_builtin_commands(creg)
    spy = _SpyModelService(available=available, enabled=enabled)
    provider = LlamaCppLocalProvider(spy)  # type: ignore[arg-type]
    router = BrainRouter(tool_registry=treg, command_registry=creg, config=cfg, planner_provider=provider)
    return router, spy


def test_deterministic_negation_and_ambiguity_never_hit_local_model() -> None:
    router, spy = _build_router(enabled=True, available=True)

    for text in ("open notepad", "volume 30% kar do", "help", "model status"):
        dec = router.route(text)
        assert dec.status == RoutingDecisionStatus.MATCHED
        assert dec.route_type in {RouteType.DETERMINISTIC_RULE, RouteType.EXISTING_COMMAND}
        assert dec.executed is False

    neg = router.route("don't open chrome")
    assert neg.status == RoutingDecisionStatus.NEGATED

    amb = router.route("open it")
    assert amb.status == RoutingDecisionStatus.CLARIFICATION_REQUIRED

    assert spy.generate_calls == 0
    assert spy.load_calls == 0


def test_unresolved_preview_uses_model_without_tool_execution() -> None:
    router, spy = _build_router(enabled=True, available=True)
    res = router.preview_with_model("explain why RAM matters for a desktop PC")
    assert spy.generate_calls == 1
    assert res["used_model"] is True
    assert res["preview_only"] is True
    assert res["tool_execution_performed"] is False
    rd = res["routing_decision"]
    assert rd["tool_proposal"] is None
    assert rd["executed"] is False
    assert "RAM stores active programs" in res["model_inference"]["generated_text"]


def test_disabled_model_stays_unloaded_on_unresolved_request() -> None:
    router, spy = _build_router(enabled=False, available=True)
    res = router.preview_with_model("explain quantum physics simply")
    assert spy.generate_calls == 0
    assert res["used_model"] is False
    assert res["tool_execution_performed"] is False
