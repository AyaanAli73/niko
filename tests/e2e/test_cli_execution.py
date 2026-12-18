"""End-to-end CLI subprocess tests for `python -m jarvis_lite`."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest


@pytest.mark.e2e
def test_cli_help_and_version_subprocess() -> None:
    for flag in ("--help", "--version"):
        proc = subprocess.run(
            [sys.executable, "-m", "jarvis_lite", flag],
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        assert proc.returncode == 0
        assert proc.stdout.strip()


@pytest.mark.e2e
@pytest.mark.parametrize("cmd", ["status", "ram", "profile", "doctor"])
def test_cli_oneshot_commands_subprocess(cmd: str) -> None:
    proc = subprocess.run(
        [sys.executable, "-m", "jarvis_lite", "--command", cmd, "--json"],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert proc.returncode == 0
    payload = json.loads(proc.stdout)
    assert payload["schema_version"] == 1
    assert payload["status"] in {"SUCCESS", "WARNING"}


@pytest.mark.e2e
def test_cli_list_commands_and_error_codes() -> None:
    list_proc = subprocess.run(
        [sys.executable, "-m", "jarvis_lite", "--list-commands"],
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )
    assert list_proc.returncode == 0
    assert "system.memory" in list_proc.stdout

    unk_proc = subprocess.run(
        [sys.executable, "-m", "jarvis_lite", "--command", "unknown command xyz", "--no-color"],
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )
    assert unk_proc.returncode == 1

    bad_proc = subprocess.run(
        [sys.executable, "-m", "jarvis_lite", "--json"],
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
    )
    assert bad_proc.returncode == 2
