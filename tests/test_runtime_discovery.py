"""Unit tests for llama.cpp runtime discovery, compatibility flags, and DLL/missing binary errors."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from jarvis_lite.brain.local_model.errors import MODEL_RUNTIME_DLL_MISSING, MODEL_RUNTIME_MISSING
from jarvis_lite.brain.local_model.launch_config import build_launch_configuration
from jarvis_lite.brain.local_model.models import CpuProfileSettings, RuntimeInspection
from jarvis_lite.brain.local_model.runtime_discovery import discover_runtime


def test_discover_runtime_reports_missing_directory(tmp_path: Path) -> None:
    insp = discover_runtime(project_root=tmp_path, runtime_directory="runtimes/llama_cpp")
    assert insp.found is False
    assert insp.error_code == MODEL_RUNTIME_MISSING


def test_discover_runtime_detects_missing_dll_exit_code(tmp_path: Path, monkeypatch) -> None:
    rt_dir = tmp_path / "runtimes" / "llama_cpp"
    rt_dir.mkdir(parents=True)
    exe = rt_dir / "llama-server.exe"
    exe.write_bytes(b"MZ-DUMMY")

    def fake_run(*_args, **_kwargs):
        return SimpleNamespace(returncode=-1073741515, stdout="", stderr="llama.dll was not found")

    monkeypatch.setattr("jarvis_lite.brain.local_model.runtime_discovery.subprocess.run", fake_run)
    insp = discover_runtime(project_root=tmp_path, runtime_directory=rt_dir, probe_help=True)
    assert insp.found is True
    assert insp.error_code == MODEL_RUNTIME_DLL_MISSING


def test_build_launch_configuration_enforces_safe_loopback_flags(tmp_path: Path) -> None:
    exe = tmp_path / "runtimes" / "llama_cpp" / "llama-server.exe"
    exe.parent.mkdir(parents=True)
    exe.write_bytes(b"MZ")
    model = tmp_path / "models" / "llm" / "qwen.gguf"
    model.parent.mkdir(parents=True)
    model.write_bytes(b"GGUF\x03\x00\x00\x00")

    insp = RuntimeInspection(
        found=True,
        executable_path=str(exe),
        runtime_directory=str(exe.parent),
        supported_flags=(
            "--host",
            "--port",
            "--model",
            "--ctx-size",
            "--threads",
            "--n-gpu-layers",
            "--parallel",
            "--no-webui",
            "--offline",
            "--api-key",
            "--alias",
        ),
    )
    prof = CpuProfileSettings(profile_name="balanced", context_tokens=1024, threads=2, max_output_tokens=128)
    cfg = build_launch_configuration(
        runtime_info=insp,
        model_path=model,
        model_id="qwen2_5_0_5b_instruct_q4_k_m",
        cpu_profile=prof,
        host="127.0.0.1",
        requested_port=0,
        allow_runtime_native_tools=False,
    )
    assert cfg.host == "127.0.0.1"
    assert cfg.port > 0
    assert len(cfg.api_token) >= 24
    assert "--host" in cfg.argv and "127.0.0.1" in cfg.argv
    assert "--no-webui" in cfg.argv
    assert "--offline" in cfg.argv
    assert "--n-gpu-layers" in cfg.argv and "0" in cfg.argv
    assert "--jinja" not in cfg.argv
