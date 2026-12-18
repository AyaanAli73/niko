"""Mocked unit tests for optional MediaController & MediaToolService (Section 74)."""

from __future__ import annotations

import threading

from jarvis_lite.tools.media import MediaToolService
from jarvis_lite.tools.system_control.media_controller import MediaController
from jarvis_lite.tools.system_control.models import (
    SystemControlOperation,
    SystemControlRequest,
    SystemControlStatus,
    SystemVerificationLevel,
)
from jarvis_lite.tools.windows_native.media_backend import RawMediaSession


class _MockMediaBackend:
    def __init__(self, sessions: list[RawMediaSession], *, native_ok: bool = True, next_ok: bool = True) -> None:
        self.sessions = sessions
        self.native_ok = native_ok
        self.next_ok = next_ok
        self.actions: list[tuple[str, str]] = []
        self.global_keys: list[str] = []

    def is_native_session_api_available(self) -> bool:
        return self.native_ok

    def list_sessions(self) -> list[RawMediaSession]:
        return list(self.sessions)

    def control_session(self, session_id: str, action: str) -> tuple[bool, str, str | None]:
        self.actions.append((session_id, action))
        if not self.next_ok:
            return False, "Session disappeared.", None
        if action == "pause":
            return True, "Paused.", "PAUSED"
        if action == "play":
            return True, "Playing.", "PLAYING"
        return True, f"Sent {action}.", None

    def send_global_media_key(self, action: str) -> tuple[bool, str]:
        self.global_keys.append(action)
        return True, f"Global {action} sent."


def _sess(sid: str, app: str, name: str, *, can_next: bool = True) -> RawMediaSession:
    return RawMediaSession(
        session_id=sid,
        app_id=app,
        display_name=name,
        playback_status="PLAYING",
        supports_play=True,
        supports_pause=True,
        supports_next=can_next,
        supports_previous=True,
    )


def test_media_disabled_and_no_sessions() -> None:
    svc_off = MediaToolService(backend=_MockMediaBackend([]))
    assert svc_off.pause().status == SystemControlStatus.FEATURE_DISABLED

    ctrl = MediaController(_MockMediaBackend([], native_ok=True))
    res = ctrl.execute(
        SystemControlRequest(operation=SystemControlOperation.MEDIA_PAUSE),
        media_enabled=True,
    )
    assert res.status == SystemControlStatus.DEVICE_NOT_FOUND


def test_media_target_selection_ambiguity_and_unverified_skip() -> None:
    bk = _MockMediaBackend([_sess("s1", "spotify.exe", "Spotify"), _sess("s2", "chrome.exe", "Chrome", can_next=False)])
    ctrl = MediaController(bk)

    amb = ctrl.execute(
        SystemControlRequest(operation=SystemControlOperation.MEDIA_PAUSE),
        media_enabled=True,
        require_target_when_ambiguous=True,
    )
    assert amb.status == SystemControlStatus.INVALID_ARGUMENT
    assert amb.error_code == "AMBIGUOUS_MEDIA_SESSION"

    ok_spot = ctrl.execute(
        SystemControlRequest(operation=SystemControlOperation.MEDIA_PAUSE, target_device="spotify"),
        media_enabled=True,
    )
    assert ok_spot.status == SystemControlStatus.SUCCESS_VERIFIED
    assert ok_spot.verification_level == SystemVerificationLevel.STATE_READBACK_VERIFIED

    # Chrome doesn't support next -> rejected
    unsup_next = ctrl.execute(
        SystemControlRequest(operation=SystemControlOperation.MEDIA_NEXT, target_device="chrome"),
        media_enabled=True,
    )
    assert unsup_next.status == SystemControlStatus.UNSUPPORTED_OPERATION

    # Spotify next is request-accepted (state unverified)
    nxt = ctrl.execute(
        SystemControlRequest(operation=SystemControlOperation.MEDIA_NEXT, target_device="spotify"),
        media_enabled=True,
    )
    assert nxt.status == SystemControlStatus.ACTION_REQUESTED_UNVERIFIED
    assert nxt.verification_level == SystemVerificationLevel.REQUEST_ACCEPTED


def test_global_fallback_never_claims_app_target_and_respects_cancel() -> None:
    bk = _MockMediaBackend([], native_ok=False)
    ctrl = MediaController(bk)

    r_app = ctrl.execute(
        SystemControlRequest(operation=SystemControlOperation.MEDIA_NEXT, target_device="spotify"),
        media_enabled=True,
        allow_global_media_key_fallback=True,
    )
    assert r_app.status == SystemControlStatus.UNSUPPORTED_OPERATION
    assert bk.global_keys == []

    r_next = ctrl.execute(
        SystemControlRequest(operation=SystemControlOperation.MEDIA_NEXT),
        media_enabled=True,
        allow_global_media_key_fallback=True,
    )
    assert r_next.status == SystemControlStatus.ACTION_REQUESTED_UNVERIFIED
    assert bk.global_keys == ["next"]

    tok = threading.Event()
    tok.set()
    r_canc = ctrl.execute(
        SystemControlRequest(operation=SystemControlOperation.MEDIA_PAUSE, cancellation_token=tok),
        media_enabled=True,
    )
    assert r_canc.status == SystemControlStatus.CANCELLED
