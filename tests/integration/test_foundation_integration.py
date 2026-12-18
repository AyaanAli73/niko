"""Foundation integration tests combining real Phase 01 components."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest

from diagnostics.hardware import CPUInfo, DriveStorageInfo, MemoryInfo, StorageInfo
from diagnostics.system_info import SystemInfo
from jarvis_lite.commands.models import CommandResultStatus
from jarvis_lite.config.errors import ConfigurationParseError
from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.core.application import JarvisApplication
from jarvis_lite.core.lifecycle import LifecycleState


@pytest.mark.integration
def test_hardware_profile_and_config_integration(tmp_project_dir: Path) -> None:
    """Integration A: Synthetic hardware metrics -> ConfigurationManager -> effective profile."""
    fake_sys = SystemInfo(
        os_name="Windows",
        windows_edition="Home",
        windows_version="11",
        windows_build=22631,
        os_architecture="AMD64",
        python_architecture="64bit",
        python_version="3.14.4",
        supports_x64_runtime=True,
        is_os_compatible=True,
    )
    fake_cpu = CPUInfo(
        manufacturer="GenuineIntel",
        model_name="Synthetic CPU",
        architecture="AMD64",
        physical_cores=4,
        logical_processors=8,
        current_utilization_percent=10.0,
        avg_utilization_percent=10.0,
        current_freq_mhz=2400.0,
        max_freq_mhz=3600.0,
        avx_support="supported",
        avx2_support="supported",
        sse42_support="supported",
        instruction_detection_method="synthetic",
    )
    fake_mem = MemoryInfo(
        total_mib=8192.0,
        available_mib=4096.0,
        used_mib=4096.0,
        usage_percent=50.0,
        swap_total_mib=2048.0,
        swap_used_mib=0.0,
        swap_percent=0.0,
        high_memory_pressure=False,
    )
    fake_storage = StorageInfo(
        system_drive="C:",
        project_drive="D:",
        drives_differ=True,
        drives=[
            DriveStorageInfo("D:", "project", 200.0, 100.0, 100.0, 50.0, "SSD")
        ],
        project_free_gib=100.0,
        budget_status="ok",
    )

    (tmp_project_dir / "config" / "config.toml").write_text(
        'schema_version = 1\n[performance]\nprofile = "auto"\n',
        encoding="utf-8",
    )
    with patch("jarvis_lite.config.profiles.collect_system_info", return_value=fake_sys), patch(
        "jarvis_lite.config.profiles.collect_cpu_info", return_value=fake_cpu
    ), patch("jarvis_lite.config.profiles.collect_memory_info", return_value=fake_mem), patch(
        "jarvis_lite.config.profiles.collect_storage_info", return_value=fake_storage
    ):
        mgr = ConfigurationManager(project_root=tmp_project_dir)
        snap = mgr.load()

    assert snap.recommended_hardware_profile == "balanced"
    assert snap.effective_profile == "balanced"
    assert snap.config.performance.memory_hard_limit_mb == 1536


@pytest.mark.integration
def test_config_and_profile_command_integration(jarvis_app: JarvisApplication) -> None:
    """Integration B: ConfigurationManager + CommandService profile command."""
    res = jarvis_app.command_service.process_text("profile")
    assert res.status in {CommandResultStatus.SUCCESS, CommandResultStatus.WARNING}
    assert res.data["effective_profile"] == "balanced"


@pytest.mark.integration
def test_hardware_metrics_and_ram_command(
    jarvis_app: JarvisApplication, synthetic_memory_ok: MemoryInfo
) -> None:
    """Integration C: Controlled memory snapshot -> ram command structured data."""
    with patch(
        "jarvis_lite.commands.handlers.system.collect_memory_info",
        return_value=synthetic_memory_ok,
    ):
        res = jarvis_app.command_service.process_text("ram")
    assert res.status == CommandResultStatus.SUCCESS
    assert res.data["total_gib"] == 8.0
    assert res.data["available_gib"] == 4.0


@pytest.mark.integration
def test_diagnostics_doctor_missing_dependency(jarvis_app: JarvisApplication) -> None:
    """Integration D: Missing psutil -> doctor command reports FAILED."""
    with patch("jarvis_lite.core.health.importlib.util.find_spec", return_value=None):
        res = jarvis_app.command_service.process_text("doctor")
    assert res.status == CommandResultStatus.FAILED
    assert res.data["foundation_ready"] is False


@pytest.mark.integration
def test_logging_and_command_execution_privacy(tmp_project_dir: Path) -> None:
    """Integration E: Logging in temp dir records metadata without raw user text."""
    app = JarvisApplication(project_root=tmp_project_dir)
    app.initialize()
    try:
        res = app.command_service.process_text("ram SECRET_TOKEN_12345")
        assert res.status == CommandResultStatus.INVALID_INPUT
    finally:
        app.shutdown()

    log_file = tmp_project_dir / "logs" / "jarvis.log"
    assert log_file.is_file()
    content = log_file.read_text(encoding="utf-8")
    assert "SECRET_TOKEN_12345" not in content
    assert "application_ready" in content


@pytest.mark.integration
def test_config_reload_failure_preserves_valid_state(tmp_project_dir: Path) -> None:
    """Integration F: Invalid TOML reload fails safely and keeps last valid snapshot."""
    mgr = ConfigurationManager(
        project_root=tmp_project_dir,
        profile_resolver=lambda p, _r: ("balanced", "balanced" if p == "auto" else p, [], []),
    )
    snap1 = mgr.load()
    assert snap1.effective_profile == "balanced"

    (tmp_project_dir / "config" / "config.toml").write_text("bad = [", encoding="utf-8")
    with pytest.raises(ConfigurationParseError):
        mgr.reload()
    assert mgr.get_snapshot().effective_profile == "balanced"


@pytest.mark.integration
def test_application_lifecycle_transitions(tmp_project_dir: Path) -> None:
    """Integration G: Lifecycle transitions CREATED -> READY -> RUNNING -> STOPPED."""
    mgr = ConfigurationManager(
        project_root=tmp_project_dir,
        profile_resolver=lambda p, _r: ("balanced", "balanced" if p == "auto" else p, [], []),
    )
    app = JarvisApplication(project_root=tmp_project_dir, config_manager=mgr)
    assert app.state == LifecycleState.CREATED
    app.initialize()
    assert app.state == LifecycleState.READY
    app.mark_running()
    assert app.state == LifecycleState.RUNNING
    res = app.command_service.process_text("exit")
    assert res.presentation_action == "exit_session"
    app.shutdown()
    assert app.state == LifecycleState.STOPPED
