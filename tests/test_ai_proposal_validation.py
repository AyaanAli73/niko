"""Tests for 18-step independent ProposalValidator across valid and invalid fixture JSONL suites."""

from __future__ import annotations

import json
from pathlib import Path

from jarvis_lite.brain.planning.catalog_selector import CandidateSelector
from jarvis_lite.brain.planning.proposal_validator import ProposalValidator
from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.config.paths import resolve_project_root
from jarvis_lite.tools.catalog import register_builtin_tools
from jarvis_lite.tools.registry import ToolRegistry


def _make_validator():
    root = resolve_project_root()
    cfg = ConfigurationManager(project_root=root).load().config
    treg = ToolRegistry()
    register_builtin_tools(treg, finalize=True)
    selector = CandidateSelector(tool_registry=treg, config=cfg)
    validator = ProposalValidator(tool_registry=treg, config=cfg)
    return selector, validator, treg


def test_valid_proposal_fixtures_pass_validation() -> None:
    selector, validator, _ = _make_validator()
    fixtures = Path("tests/fixtures/planning/valid_proposals.jsonl").read_text(encoding="utf-8").splitlines()
    for line in fixtures:
        if not line.strip():
            continue
        case = json.loads(line)
        _, snap = selector.select_candidates(user_text=case["user_text"], request_id=case["case_id"], max_tools=6)
        rep = validator.validate_raw_proposal(
            raw_text=case["raw"],
            user_text=case["user_text"],
            catalog_snapshot=snap,
            request_id=case["case_id"],
        )
        assert rep.valid is True, f"Failed {case['case_id']}: {rep.error_code} {rep.message}"
        assert rep.proposal is not None
        assert rep.proposal.kind.value == case["expected_kind"]


def test_invalid_proposal_fixtures_are_all_rejected() -> None:
    selector, validator, _ = _make_validator()
    fixtures = Path("tests/fixtures/planning/invalid_proposals.jsonl").read_text(encoding="utf-8").splitlines()
    for line in fixtures:
        if not line.strip():
            continue
        case = json.loads(line)
        _, snap = selector.select_candidates(user_text=case["user_text"], request_id=case["case_id"], max_tools=6)
        rep = validator.validate_raw_proposal(
            raw_text=case["raw"],
            user_text=case["user_text"],
            catalog_snapshot=snap,
            request_id=case["case_id"],
        )
        assert rep.valid is False, f"Unexpectedly accepted {case['case_id']}"
        assert rep.error_code == case["expected_code"], f"{case['case_id']} got {rep.error_code}, expected {case['expected_code']}"


def test_tool_outside_candidate_catalog_snapshot_is_rejected() -> None:
    selector, validator, _ = _make_validator()
    # Select purely audio candidates for a sound prompt
    _c, snap = selector.select_candidates(
        user_text="Volume 40 kar do",
        request_id="req-out-of-cat",
        category_filter="AUDIO",
        max_tools=4,
    )
    assert not snap.contains_tool("apps.open")
    rep = validator.validate_raw_proposal(
        raw_text='{"schema_version":1,"kind":"action","tool_id":"apps.open","arguments":{"alias":"notepad"}}',
        user_text="Volume 40 kar do",
        catalog_snapshot=snap,
        request_id="req-out-of-cat",
    )
    assert rep.valid is False
    assert rep.error_code == "AI_TOOL_NOT_IN_CATALOG"
