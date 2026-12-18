"""Tests for Part 9.3 Windows application continuation and foreground change detection."""

from __future__ import annotations

from niko.agent.context.manager import ContextManager
from niko.agent.context.models import (
    ContextRecord,
    ContextResolutionStatus,
    ContextType,
)
from niko.config import ConfigurationManager


def test_application_continuation_detects_foreground_switch() -> None:
    fg_app = ["notepad"]
    cfg = ConfigurationManager().load().config
    mgr = ContextManager(
        config=cfg,
        window_probe=lambda app, _wid: (fg_app[0] == app, f"Active app changed to {fg_app[0]}"),
        clock=lambda: 30.0,
    )
    mgr.store.publish_record(
        ContextRecord(
            context_id="ctx_np",
            context_type=ContextType.APPLICATION_CONTEXT,
            source_job_id="j1",
            source_plan_id="p1",
            source_step_id="s1",
            created_at_monotonic=30.0,
            last_verified_monotonic=30.0,
            expires_at_monotonic=150.0,
            max_lifetime_monotonic=330.0,
            context_generation=0,
            app_identity="notepad",
            window_id="w_101",
            window_title="Untitled - Notepad",
        )
    )

    r_ok = mgr.resolve_user_input("Ab usmein hello world likho")
    assert r_ok.resolution_status == ContextResolutionStatus.RESOLVED
    assert r_ok.grounded_instruction == 'Open notepad and type "hello world"'

    fg_app[0] = "chrome"
    r_changed = mgr.resolve_user_input("Ab usmein hello world likho")
    assert r_changed.resolution_status == ContextResolutionStatus.APPLICATION_CHANGED
