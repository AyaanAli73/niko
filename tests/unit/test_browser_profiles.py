"""Unit tests for JARVIS isolated browser profile isolation, locking, and cleanup."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from jarvis_lite.tools.browser_control.errors import BrowserProfileError
from jarvis_lite.tools.browser_control.models import BrowserProfileMode
from jarvis_lite.tools.browser_control.profile_manager import (
    LOCK_FILENAME,
    MARKER_FILENAME,
    BrowserProfileManager,
)


@pytest.mark.unit
def test_ephemeral_profile_created_and_cleaned_up(tmp_path: Path) -> None:
    mgr = BrowserProfileManager(tmp_path, profile_directory="data/browser/profiles")
    spec = mgr.prepare_profile(
        mode=BrowserProfileMode.EPHEMERAL,
        browser_id="google_chrome",
        session_id="bsess_12345678",
    )
    pdir = Path(spec.profile_dir)
    assert spec.ephemeral is True
    assert spec.owned_by_jarvis is True
    assert pdir.is_dir()
    assert (pdir / MARKER_FILENAME).is_file()
    assert (pdir / LOCK_FILENAME).is_file()

    removed, warnings = mgr.release_profile(spec)
    assert warnings == []
    assert removed is True
    assert not pdir.exists()


@pytest.mark.unit
def test_persistent_profile_reused_and_preserves_files(tmp_path: Path) -> None:
    mgr = BrowserProfileManager(tmp_path, profile_directory="data/browser/profiles")
    spec1 = mgr.prepare_profile(
        mode=BrowserProfileMode.PERSISTENT,
        browser_id="google_chrome",
        session_id="bsess_first",
    )
    pdir = Path(spec1.profile_dir)
    marker_file = pdir / "custom_state.txt"
    marker_file.write_text("saved", encoding="utf-8")

    removed, warnings = mgr.release_profile(spec1)
    assert removed is False
    assert warnings == []
    assert pdir.is_dir()
    assert marker_file.is_file()

    spec2 = mgr.prepare_profile(
        mode=BrowserProfileMode.PERSISTENT,
        browser_id="google_chrome",
        session_id="bsess_second",
    )
    assert spec2.profile_dir == spec1.profile_dir
    assert spec2.created is False
    mgr.release_profile(spec2)


@pytest.mark.unit
def test_profile_lock_conflict_raises(tmp_path: Path) -> None:
    mgr = BrowserProfileManager(tmp_path, profile_directory="data/browser/profiles")
    spec1 = mgr.prepare_profile(
        mode=BrowserProfileMode.PERSISTENT,
        browser_id="google_chrome",
        session_id="bsess_owner",
    )
    # Lock file belongs to current PID under another session ID
    with pytest.raises(BrowserProfileError) as exc_info:
        mgr.prepare_profile(
            mode=BrowserProfileMode.PERSISTENT,
            browser_id="google_chrome",
            session_id="bsess_contender",
        )
    assert exc_info.value.error_code == "BROWSER_PROFILE_LOCKED"
    mgr.release_profile(spec1)


@pytest.mark.unit
def test_rejects_unowned_non_empty_profile_and_escaping_paths(tmp_path: Path) -> None:
    with pytest.raises(BrowserProfileError):
        BrowserProfileManager(tmp_path, profile_directory="../outside")
    with pytest.raises(BrowserProfileError):
        BrowserProfileManager(tmp_path, profile_directory=str(Path("C:/Users/Someone/AppData/Local/Google/Chrome/User Data")))

    mgr = BrowserProfileManager(tmp_path, profile_directory="data/browser/profiles")
    rogue_dir = tmp_path / "data" / "browser" / "profiles" / "jarvis_google_chrome"
    rogue_dir.mkdir(parents=True)
    (rogue_dir / "Cookies").write_text("personal", encoding="utf-8")

    with pytest.raises(BrowserProfileError) as exc_info:
        mgr.prepare_profile(
            mode=BrowserProfileMode.PERSISTENT,
            browser_id="google_chrome",
            session_id="bsess_hijack",
        )
    assert exc_info.value.error_code == "BROWSER_PROFILE_INVALID"
    assert json.dumps({"pid": os.getpid()})
