"""Bounded read-only process inspection using psutil."""

from __future__ import annotations

import os
from pathlib import Path

import psutil

from jarvis_lite.tools.application_registry.models import ProcessRecord


def find_matching_processes(
    expected_process_names: tuple[str, ...],
    *,
    expected_exe_path: str | None = None,
) -> list[ProcessRecord]:
    """Return matching running processes without reading command lines or memory."""
    target_names = {n.lower() for n in expected_process_names if n}
    if not target_names:
        return []

    norm_expected_exe = (
        os.path.normcase(str(Path(expected_exe_path).resolve()))
        if expected_exe_path
        else None
    )
    matches: list[ProcessRecord] = []

    for proc in psutil.process_iter(attrs=["pid", "name", "create_time"]):
        try:
            info = proc.info
            pname = str(info.get("name") or "")
            if pname.lower() not in target_names:
                continue

            exe_str: str | None = None
            try:
                exe_str = proc.exe()
            except (psutil.AccessDenied, psutil.NoSuchProcess, psutil.ZombieProcess, OSError):
                exe_str = None

            if norm_expected_exe and exe_str:
                try:
                    if os.path.normcase(str(Path(exe_str).resolve())) != norm_expected_exe:
                        # Allow WindowsApps / broker mismatch only when name matches and path differs
                        # only if exe_str is NOT completely unrelated; still record if exe matches or is None
                        continue
                except OSError:
                    pass

            matches.append(
                ProcessRecord(
                    pid=int(info["pid"]),
                    name=pname,
                    exe_path=exe_str,
                    create_time=float(info["create_time"])
                    if info.get("create_time") is not None
                    else None,
                )
            )
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            continue
    return matches
