"""Tests for Part 8.4 foreground window & focus validation."""

from __future__ import annotations

import pytest

from jarvis_lite.vision.targeting.errors import ScreenTargetingError
from jarvis_lite.vision.targeting.models import SelectedTargetRecord
from jarvis_lite.vision.targeting.validators import validate_foreground_and_focus
from jarvis_lite.vision.windows.foreground_resolver import ResolvedForegroundTarget


def test_foreground_mismatch_and_protected_target_rejected() -> None:
    rec = SelectedTargetRecord(
        target_reference="T001",
        session_id="s1",
        original_observation_id="obs-1",
        original_element_reference="E001",
        source_backend="uia",
        approved_target_scope="Notepad",
        target_identity_fingerprint="fp-101",
        target_hwnd=101,
        target_pid=202,
    )

    # Another window is foreground
    other_fg = ResolvedForegroundTarget(
        found=True,
        allowed=True,
        hwnd=999,
        pid=202,
        identity_fingerprint="fp-999",
    )
    with pytest.raises(ScreenTargetingError) as exc_fg:
        validate_foreground_and_focus(rec, foreground_target=other_fg, require_foreground=True)
    assert exc_fg.value.code == "FOREGROUND_MISMATCH"

    # Protected foreground target rejected
    prot_fg = ResolvedForegroundTarget(
        found=True,
        allowed=False,
        hwnd=101,
        pid=202,
        reason="Protected UAC or credential window",
    )
    with pytest.raises(ScreenTargetingError) as exc_prot:
        validate_foreground_and_focus(rec, foreground_target=prot_fg, require_foreground=True)
    assert exc_prot.value.code == "PERMISSION_DENIED"
