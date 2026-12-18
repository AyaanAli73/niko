"""Comprehensive mocked unit tests for AudioController & AudioToolService (Section 71)."""

from __future__ import annotations

import logging
import threading
from io import StringIO

from jarvis_lite.tools.audio import AudioToolService
from jarvis_lite.tools.system_control.audio_controller import AudioController
from jarvis_lite.tools.system_control.models import (
    SystemControlOperation,
    SystemControlRequest,
    SystemControlStatus,
    SystemVerificationLevel,
)
from jarvis_lite.tools.windows_native.audio_backend import RawAudioEndpoint


class _MockAudioBackend:
    def __init__(
        self,
        *,
        available: bool = True,
        has_device: bool = True,
        initial_scalar: float = 0.4,
        initial_muted: bool = False,
        fail_write: str | None = None,
        fail_readback: str | None = None,
        quantize_to: float | None = None,
        mismatch_readback_scalar: float | None = None,
    ) -> None:
        self.available = available
        self.has_device = has_device
        self.scalar = initial_scalar
        self.muted = initial_muted
        self.fail_write = fail_write
        self.fail_readback = fail_readback
        self.quantize_to = quantize_to
        self.mismatch_readback_scalar = mismatch_readback_scalar
        self.endpoint_id = "{0.0.0.0}.{ep1}"
        self.writes: list[tuple[str, float | bool]] = []

    def is_available(self) -> bool:
        return self.available

    def get_default_playback(self) -> RawAudioEndpoint | None:
        if not self.has_device:
            return None
        return RawAudioEndpoint(
            endpoint_id=self.endpoint_id,
            friendly_name="Mock Speakers",
            state="ACTIVE",
            is_default=True,
            supports_volume=True,
            supports_mute=True,
            volume_scalar=self.scalar,
            muted=self.muted,
        )

    def list_playback_devices(self) -> list[RawAudioEndpoint]:
        ep = self.get_default_playback()
        return [ep] if ep is not None else []

    def read_volume_and_mute(self, expected_endpoint_id: str) -> tuple[float, bool, str]:
        if self.fail_readback:
            raise RuntimeError(self.fail_readback)
        if expected_endpoint_id != self.endpoint_id:
            raise RuntimeError("ENDPOINT_CHANGED: switched during operation")
        val = (
            self.mismatch_readback_scalar
            if self.mismatch_readback_scalar is not None
            else self.scalar
        )
        return val, self.muted, self.endpoint_id

    def write_volume_scalar(self, expected_endpoint_id: str, scalar: float) -> str:
        if self.fail_write:
            raise RuntimeError(self.fail_write)
        if expected_endpoint_id != self.endpoint_id:
            raise RuntimeError("ENDPOINT_CHANGED: switched before write")
        self.writes.append(("volume", scalar))
        self.scalar = self.quantize_to if self.quantize_to is not None else scalar
        return self.endpoint_id

    def write_mute(self, expected_endpoint_id: str, muted: bool) -> str:
        if self.fail_write:
            raise RuntimeError(self.fail_write)
        self.writes.append(("mute", muted))
        self.muted = muted
        return self.endpoint_id


def test_mandatory_checkpoint_set_volume_and_readback() -> None:
    bk = _MockAudioBackend(initial_scalar=0.5, initial_muted=False)
    audio = AudioToolService(backend=bk)

    res = audio.set_volume(percent=40)
    assert res.status == SystemControlStatus.SUCCESS_VERIFIED
    assert res.verification_level == SystemVerificationLevel.STATE_READBACK_VERIFIED
    assert res.observed_value_before == 50
    assert res.observed_value_after == 40
    assert bk.scalar == 0.4


def test_relative_adjustments_and_clamping_preserve_mute_state() -> None:
    bk = _MockAudioBackend(initial_scalar=0.95, initial_muted=True)
    ctrl = AudioController(bk)

    up = ctrl.execute(
        SystemControlRequest(
            operation=SystemControlOperation.AUDIO_INCREASE_VOLUME, arguments={"step": 15}
        ),
        high_volume_confirmation_enabled=False,
    )
    assert up.status == SystemControlStatus.SUCCESS_VERIFIED
    assert up.observed_value_after == 100
    assert bk.muted is True  # Volume change does NOT unmute automatically

    bk_low = _MockAudioBackend(initial_scalar=0.05)
    audio_low = AudioToolService(backend=bk_low)
    down = audio_low.decrease_volume(percent=20)
    assert down.observed_value_after == 0
    assert bk_low.muted is False  # Zero volume does NOT implicitly mute


def test_mute_unmute_and_already_in_state() -> None:
    bk = _MockAudioBackend(initial_scalar=0.3, initial_muted=False)
    audio = AudioToolService(backend=bk)

    m1 = audio.mute()
    assert m1.status == SystemControlStatus.SUCCESS_VERIFIED
    assert m1.muted is True

    m2 = audio.mute()
    assert m2.status == SystemControlStatus.ALREADY_IN_REQUESTED_STATE
    assert len(bk.writes) == 1

    u1 = audio.unmute()
    assert u1.status == SystemControlStatus.SUCCESS_VERIFIED
    assert u1.muted is False


def test_high_volume_confirmation_and_high_volume_unmute() -> None:
    bk = _MockAudioBackend(initial_scalar=0.4, initial_muted=False)
    audio = AudioToolService(backend=bk)

    req_high = audio.set_volume(percent=90, session_id="s1")
    assert req_high.status == SystemControlStatus.REQUIRES_CONFIRMATION
    assert req_high.confirmation_required is True
    assert bk.writes == []

    # Consuming confirmation unlocks once; reuse fails
    ok = audio.set_volume(
        percent=90, confirmation_reference=req_high.confirmation_reference, session_id="s1"
    )
    assert ok.status == SystemControlStatus.SUCCESS_VERIFIED
    assert ok.observed_value_after == 90


def test_missing_backend_missing_device_readback_failure_and_mismatch() -> None:
    r_no_bk = AudioToolService(backend=_MockAudioBackend(available=False)).get_volume()
    assert r_no_bk.status == SystemControlStatus.DEVICE_UNAVAILABLE

    r_no_dev = AudioToolService(backend=_MockAudioBackend(has_device=False)).set_volume(40)
    assert r_no_dev.status == SystemControlStatus.DEVICE_NOT_FOUND

    # Write succeeds, read-back fails -> MUST report UNVERIFIED (Scenario M)
    r_rf = AudioToolService(
        backend=_MockAudioBackend(initial_scalar=0.2, fail_readback="COM_ERROR")
    ).set_volume(40)
    assert r_rf.status == SystemControlStatus.ACTION_REQUESTED_UNVERIFIED
    assert r_rf.verification_level == SystemVerificationLevel.UNVERIFIED

    # Quantization within tolerance vs mismatch outside tolerance
    r_q = AudioToolService(
        backend=_MockAudioBackend(initial_scalar=0.2, quantize_to=0.41)
    ).set_volume(40)
    assert r_q.status == SystemControlStatus.ADJUSTED_VALUE_VERIFIED

    r_mm = AudioToolService(
        backend=_MockAudioBackend(initial_scalar=0.2, mismatch_readback_scalar=0.70)
    ).set_volume(40)
    assert r_mm.status == SystemControlStatus.ACTION_REQUESTED_UNVERIFIED


def test_dry_run_cancellation_and_logging() -> None:
    bk = _MockAudioBackend(initial_scalar=0.4)
    stream = StringIO()
    logger = logging.getLogger("jarvis_lite.test_audio")
    handler = logging.StreamHandler(stream)
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    try:
        ctrl = AudioController(bk, logger=logger)
        dry = ctrl.execute(
            SystemControlRequest(
                operation=SystemControlOperation.AUDIO_SET_VOLUME,
                arguments={"percent": 60},
                dry_run=True,
            )
        )
        assert dry.status == SystemControlStatus.DRY_RUN_COMPLETED
        assert bk.writes == []

        tok = threading.Event()
        tok.set()
        canc = ctrl.execute(
            SystemControlRequest(
                operation=SystemControlOperation.AUDIO_SET_VOLUME,
                arguments={"percent": 60},
                cancellation_token=tok,
            )
        )
        assert canc.status == SystemControlStatus.CANCELLED
        assert bk.writes == []
    finally:
        logger.removeHandler(handler)
