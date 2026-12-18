"""Core unit tests and Part 5.1 original blueprint checkpoints for BrainRouter."""

from __future__ import annotations

import json

from jarvis_lite.brain.models import RouteType, RoutingDecisionStatus
from jarvis_lite.brain.router import BrainRouter
from jarvis_lite.commands.handlers import register_builtin_commands
from jarvis_lite.commands.registry import CommandRegistry
from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.tools.catalog import register_builtin_tools
from jarvis_lite.tools.registry import ToolRegistry


def _make_router(*, preferred_browser: str = "google_chrome") -> BrainRouter:
    snap = ConfigurationManager().load(
        runtime_overrides={"applications": {"preferred_browser": preferred_browser}}
    )
    treg = ToolRegistry()
    register_builtin_tools(treg, finalize=True)
    creg = CommandRegistry()
    register_builtin_commands(creg)
    return BrainRouter(tool_registry=treg, command_registry=creg, config=snap.config)


def test_checkpoint_a_open_chrome() -> None:
    router = _make_router()
    dec = router.route("Open Chrome")
    assert dec.status == RoutingDecisionStatus.MATCHED
    assert dec.route_type == RouteType.DETERMINISTIC_RULE
    assert dec.tool_proposal is not None
    assert dec.tool_proposal.tool_id == "apps.open"
    assert dec.tool_proposal.arguments == {"alias": "google_chrome"}
    assert dec.executed is False


def test_checkpoint_b_browser_khol_do_uses_configured_browser() -> None:
    router_edge = _make_router(preferred_browser="microsoft_edge")
    dec = router_edge.route("browser khol do")
    assert dec.status == RoutingDecisionStatus.MATCHED
    assert dec.tool_proposal is not None
    assert dec.tool_proposal.tool_id == "apps.open"
    assert dec.tool_proposal.arguments == {"alias": "microsoft_edge"}
    assert dec.executed is False


def test_checkpoint_c_open_that_thing_clarification() -> None:
    router = _make_router()
    dec = router.route("Open that thing")
    assert dec.status == RoutingDecisionStatus.CLARIFICATION_REQUIRED
    assert dec.clarification is not None
    assert "target" in dec.clarification.missing_slots
    assert dec.tool_proposal is None
    assert dec.executed is False


def test_checkpoint_d_unknown_tool_json_rejected() -> None:
    router = _make_router()
    dec = router.route(json.dumps({"tool_id": "unknown.tool", "arguments": {}}))
    assert dec.status == RoutingDecisionStatus.INVALID_ARGUMENT
    assert dec.error_code == "TOOL_NOT_FOUND"
    assert dec.tool_proposal is None


def test_checkpoint_e_youtube_literal_query() -> None:
    router = _make_router()
    dec = router.route('YouTube par "Learn Python with Ayaan" search karo')
    assert dec.status == RoutingDecisionStatus.MATCHED
    assert dec.tool_proposal is not None
    assert dec.tool_proposal.tool_id == "browser.search_youtube"
    assert dec.tool_proposal.arguments["query"] == "Learn Python with Ayaan"


def test_checkpoint_f_chrome_mat_kholo_negated() -> None:
    router = _make_router()
    dec = router.route("Chrome mat kholo")
    assert dec.status == RoutingDecisionStatus.NEGATED
    assert dec.tool_proposal is None


def test_all_registered_intents_and_rules_reference_valid_tools() -> None:
    router = _make_router()
    assert len(router.intent_catalog.list_intents()) >= 50
    assert len(router.rule_registry.list_rules()) >= 50
    caps = router.inspect_capabilities()
    assert caps["tool_mapping_valid"] is True
    assert isinstance(caps["planner_available"], bool)
    assert caps["planner_status"] in {"NOT_IMPLEMENTED", "DISABLED", "AVAILABLE", "HEALTHY"}
