"""Shared isolated pytest fixtures for JARVIS Lite Phase 01 tests."""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Iterator

import pytest

from diagnostics.hardware import MemoryInfo
from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.core.application import JarvisApplication


def synthetic_balanced_resolver(
    profile: str, _root: Path
) -> tuple[str, str, list[str], list[str]]:
    """Deterministic synthetic profile resolver avoiding live WMI/PowerShell calls."""
    eff = "balanced" if profile == "auto" else profile
    return "balanced", eff, [], []


@pytest.fixture
def tmp_project_dir(tmp_path: Path) -> Path:
    """Provide an isolated temporary project directory with valid config template."""
    cfg_dir = tmp_path / "config"
    cfg_dir.mkdir(parents=True, exist_ok=True)
    src_example = Path(__file__).resolve().parents[1] / "config" / "config.example.toml"
    if src_example.is_file():
        shutil.copy2(src_example, cfg_dir / "config.example.toml")
        shutil.copy2(src_example, cfg_dir / "config.toml")
    return tmp_path


@pytest.fixture
def synthetic_memory_ok() -> MemoryInfo:
    """Synthetic normal-pressure 8 GiB memory snapshot (test fixture)."""
    return MemoryInfo(
        total_mib=8192.0,
        available_mib=4096.0,
        used_mib=4096.0,
        usage_percent=50.0,
        swap_total_mib=2048.0,
        swap_used_mib=256.0,
        swap_percent=12.5,
        high_memory_pressure=False,
    )


@pytest.fixture
def jarvis_app(tmp_project_dir: Path) -> Iterator[JarvisApplication]:
    """Initialized JarvisApplication bound to an isolated temporary directory."""
    mgr = ConfigurationManager(
        project_root=tmp_project_dir,
        profile_resolver=synthetic_balanced_resolver,
    )
    app = JarvisApplication(project_root=tmp_project_dir, config_manager=mgr)
    app.initialize()
    yield app
    app.shutdown()
