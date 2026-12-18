"""Unit tests for Unicode numeric, word, percentage, ordinal, and range validation."""

from __future__ import annotations

from jarvis_lite.brain.models import RoutingDecisionStatus
from jarvis_lite.brain.number_parser import NumericArgumentParser
from jarvis_lite.brain.router import BrainRouter
from jarvis_lite.tools.catalog import register_builtin_tools
from jarvis_lite.tools.registry import ToolRegistry


def test_numeric_parser_formats_and_ranges() -> None:
    p = NumericArgumentParser()
    for expr, expected in (
        ("40", 40),
        ("40%", 40),
        ("40 percent", 40),
        ("40 pratishat", 40),
        ("४०", 40),
        ("४० प्रतिशत", 40),
        ("forty", 40),
        ("chalis", 40),
        ("चालीस", 40),
        ("sau", 100),
        ("शून्य", 0),
    ):
        res = p.parse_number(expr, min_value=0, max_value=100)
        assert res.valid is True, f"Failed for {expr}: {res}"
        assert res.value == expected

    for bad_expr in ("200", "-10", "NaN", "infinity", "true", "4a0"):
        res = p.parse_number(bad_expr, min_value=0, max_value=100)
        assert res.valid is False, f"Unexpectedly accepted {bad_expr}"


def test_ordinal_parsing_multilingual() -> None:
    p = NumericArgumentParser()
    assert p.parse_ordinal("first") == 1
    assert p.parse_ordinal("pehli") == 1
    assert p.parse_ordinal("पहला") == 1
    assert p.parse_ordinal("dusra") == 2
    assert p.parse_ordinal("दूसरी") == 2
    assert p.parse_ordinal("teesra") == 3
    assert p.parse_ordinal("fifth") == 5


def test_absolute_vs_relative_and_no_clamping_in_router() -> None:
    treg = ToolRegistry()
    register_builtin_tools(treg, finalize=True)
    r = BrainRouter(tool_registry=treg)

    d_abs = r.route("Volume 40 kar do")
    assert d_abs.status == RoutingDecisionStatus.MATCHED
    assert d_abs.tool_proposal is not None
    assert d_abs.tool_proposal.tool_id == "audio.set_volume"
    assert d_abs.tool_proposal.arguments == {"percent": 40}

    d_inc = r.route("Volume 10 badhao")
    assert d_inc.status == RoutingDecisionStatus.MATCHED
    assert d_inc.tool_proposal is not None
    assert d_inc.tool_proposal.tool_id == "audio.increase_volume"
    assert d_inc.tool_proposal.arguments == {"step": 10}

    d_dec = r.route("Sound 5 kam karo")
    assert d_dec.status == RoutingDecisionStatus.MATCHED
    assert d_dec.tool_proposal is not None
    assert d_dec.tool_proposal.tool_id == "audio.decrease_volume"
    assert d_dec.tool_proposal.arguments == {"step": 5}

    d_def = r.route("Volume badhao")
    assert d_def.status == RoutingDecisionStatus.MATCHED
    assert d_def.tool_proposal is not None
    assert d_def.tool_proposal.tool_id == "audio.increase_volume"
    assert d_def.tool_proposal.arguments == {}

    for invalid_cmd in ("Set volume to 200", "Volume -10", "Volume NaN", "Set volume to infinity"):
        d_inv = r.route(invalid_cmd)
        assert d_inv.status == RoutingDecisionStatus.INVALID_ARGUMENT
        assert d_inv.tool_proposal is None
