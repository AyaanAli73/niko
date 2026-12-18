"""Non-destructive temporary-sandbox Windows smoke test for Phase 04 Part 4.3."""

from __future__ import annotations

import pytest

from scripts.text_edit_smoke_test import run_text_edit_smoke


@pytest.mark.smoke
def test_windows_text_edit_and_backup_sandbox_smoke() -> None:
    report = run_text_edit_smoke()
    assert report["status"] == "OK"
    assert report["created_verified"] is True
    assert report["append_verified"] is True
    assert report["append_backup_verified"] is True
    assert report["replace_verified"] is True
    assert report["replace_backup_verified"] is True
    assert report["backup_count"] >= 2
