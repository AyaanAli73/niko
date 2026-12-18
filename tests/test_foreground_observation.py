"""Tests for Part 8.1 foreground window admission, protected targets, and change detection."""

from __future__ import annotations

from pathlib import Path

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.vision.models import ObservationStatus
from jarvis_lite.vision.uia import WindowsUiaService
from jarvis_lite.vision.windows.foreground_resolver import ResolvedForegroundTarget
from jarvis_lite.vision.windows.tree_walker import TraversalResult


def test_disabled_by_default_and_protected_target_rejected() -> None:
    root = Path(__file__).resolve().parents[1]
    cfg_off = ConfigurationManager(project_root=root).load().config
    svc_off = WindowsUiaService(config=cfg_off)
    res_off = svc_off.observe_active_window(session_id="s1")
    assert res_off.status == ObservationStatus.OBSERVATION_DISABLED
    svc_off.shutdown()

    cfg_on = ConfigurationManager(project_root=root).load(
        runtime_overrides={"screen": {"enabled": True}}
    ).config

    class _ProtectedFg:
        def resolve_active(self):
            return ResolvedForegroundTarget(
                found=True,
                allowed=False,
                hwnd=999,
                pid=444,
                process_name="consent.exe",
                reason="Protected credential/security process 'consent.exe' rejected.",
            )

        def verify_unchanged(self, target):
            return True

    svc_prot = WindowsUiaService(config=cfg_on, foreground_resolver=_ProtectedFg())  # type: ignore[arg-type]
    res_prot = svc_prot.observe_active_window(session_id="s1")
    assert res_prot.status == ObservationStatus.PROTECTED_TARGET
    svc_prot.shutdown()


def test_foreground_change_mid_traversal_invalidates_observation() -> None:
    root = Path(__file__).resolve().parents[1]
    cfg_on = ConfigurationManager(project_root=root).load(
        runtime_overrides={"screen": {"enabled": True}}
    ).config

    class _ChangingFg:
        def resolve_active(self):
            return ResolvedForegroundTarget(
                found=True,
                allowed=True,
                hwnd=101,
                pid=555,
                process_name="notepad.exe",
                identity_fingerprint="fp1",
            )

        def verify_unchanged(self, target):
            return False

    class _FakeBackend:
        def observe_hwnd(self, **kwargs):
            return TraversalResult(
                elements=(),
                visited_count=1,
                retained_count=0,
                redacted_count=0,
                property_call_count=5,
                max_observed_depth=0,
                complete=True,
                truncation_reasons=(),
            )

        def shutdown(self):
            pass

    svc = WindowsUiaService(
        config=cfg_on,
        backend=_FakeBackend(),  # type: ignore[arg-type]
        foreground_resolver=_ChangingFg(),  # type: ignore[arg-type]
    )
    res = svc.observe_active_window(session_id="s1")
    assert res.status == ObservationStatus.TARGET_CHANGED
    svc.shutdown()
