"""Tests for IntentGuard and ArgumentGrounding (literal preservation, numbers, aliases, editor ambiguity)."""

from __future__ import annotations

import json

from jarvis_lite.brain.planning.catalog_selector import CandidateSelector
from jarvis_lite.brain.planning.errors import AI_ARGUMENT_NOT_GROUNDED, AI_INTENT_MISMATCH
from jarvis_lite.brain.planning.proposal_validator import ProposalValidator
from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.config.paths import resolve_project_root
from jarvis_lite.tools.catalog import register_builtin_tools
from jarvis_lite.tools.registry import ToolRegistry


def _validate(user_text: str, raw_dict: dict, *, max_tools: int = 8):
    root = resolve_project_root()
    cfg = ConfigurationManager(project_root=root).load().config
    treg = ToolRegistry()
    register_builtin_tools(treg, finalize=True)
    selector = CandidateSelector(tool_registry=treg, config=cfg)
    _, snap = selector.select_candidates(user_text=user_text, request_id="g-test", max_tools=max_tools)
    validator = ProposalValidator(tool_registry=treg, config=cfg)
    return validator.validate_raw_proposal(
        raw_text=json.dumps(raw_dict),
        user_text=user_text,
        catalog_snapshot=snap,
        request_id="g-test",
    )


def test_intent_guard_blocks_informational_and_negated_actions() -> None:
    r1 = _validate(
        "Explain how to open Chrome.",
        {"schema_version": 1, "kind": "action", "tool_id": "apps.open", "arguments": {"alias": "google_chrome"}},
    )
    assert r1.valid is False
    assert r1.error_code == AI_INTENT_MISMATCH

    r2 = _validate(
        "Chrome mat kholo.",
        {"schema_version": 1, "kind": "action", "tool_id": "apps.open", "arguments": {"alias": "google_chrome"}},
    )
    assert r2.valid is False
    assert r2.error_code == AI_INTENT_MISMATCH


def test_argument_grounding_blocks_modified_volume_or_query_or_ambiguous_editor() -> None:
    r_vol = _validate(
        "Volume 40 kar do.",
        {"schema_version": 1, "kind": "action", "tool_id": "audio.set_volume", "arguments": {"percent": 80}},
    )
    assert r_vol.valid is False
    assert r_vol.error_code == AI_ARGUMENT_NOT_GROUNDED

    r_lit = _validate(
        'Search for "Python and Java".',
        {"schema_version": 1, "kind": "action", "tool_id": "browser.search_google", "arguments": {"query": "Python"}},
    )
    assert r_lit.valid is False
    assert r_lit.error_code == AI_ARGUMENT_NOT_GROUNDED

    r_ed = _validate(
        "Open my editor.",
        {"schema_version": 1, "kind": "action", "tool_id": "apps.open", "arguments": {"alias": "vscode"}},
    )
    assert r_ed.valid is False
    assert r_ed.error_code == AI_ARGUMENT_NOT_GROUNDED

    r_code_ed = _validate(
        "I need my code editor.",
        {"schema_version": 1, "kind": "action", "tool_id": "apps.open", "arguments": {"alias": "vscode"}},
    )
    assert r_code_ed.valid is True
