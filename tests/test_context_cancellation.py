"""Tests for Part 9.3 context cancellation handling."""

from __future__ import annotations

from niko.agent.context.manager import ContextManager
from niko.agent.context.models import ContextResolutionStatus
from niko.config import ConfigurationManager


def test_cancelled_resolution_returns_cancelled_and_records_event() -> None:
    cfg = ConfigurationManager().load().config
    mgr = ContextManager(config=cfg)
    res = mgr.resolve_user_input("Pehli wali chalao", cancel_requested=True)
    assert res.resolution_status == ContextResolutionStatus.CANCELLED
    assert "CONTEXT_RESOLUTION_CANCELLED" in mgr.recent_events
