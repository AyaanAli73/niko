"""Runtime binary discovery, DLL verification, and supported CLI flag inspection."""

from __future__ import annotations

import subprocess
from pathlib import Path

from jarvis_lite.brain.local_model.errors import (
    MODEL_RUNTIME_DLL_MISSING,
    MODEL_RUNTIME_INCOMPATIBLE,
    MODEL_RUNTIME_MISSING,
)
from jarvis_lite.brain.local_model.integrity import validate_safe_local_file
from jarvis_lite.brain.local_model.models import RuntimeInspection

_CANDIDATE_FLAGS = (
    "--host",
    "--port",
    "--model",
    "--ctx-size",
    "--threads",
    "--n-gpu-layers",
    "--parallel",
    "--no-webui",
    "--offline",
    "--log-disable",
    "--api-key",
    "--alias",
)


def discover_runtime(
    *,
    project_root: Path,
    runtime_directory: str | Path = "runtimes/llama_cpp",
    executable_name: str = "llama-server.exe",
    probe_help: bool = True,
) -> RuntimeInspection:
    """Locate verified local llama.cpp server executable and inspect supported flags."""
    runtimes_root = (project_root / "runtimes").resolve()
    rt_dir = Path(runtime_directory)
    if not rt_dir.is_absolute():
        rt_dir = (project_root / rt_dir).resolve()

    if not rt_dir.exists():
        return RuntimeInspection(
            found=False,
            runtime_directory=str(rt_dir),
            error_code=MODEL_RUNTIME_MISSING,
            issues=(f"Runtime directory not found: '{runtime_directory}'.",),
        )

    exe_path = rt_dir / executable_name
    if not exe_path.is_file() and executable_name == "llama-server.exe":
        alt = rt_dir / "llama.exe"
        if alt.is_file():
            exe_path = alt

    safe_ok, safe_err = validate_safe_local_file(exe_path, approved_dir=runtimes_root)
    if not safe_ok:
        return RuntimeInspection(
            found=False,
            runtime_directory=str(rt_dir),
            error_code=MODEL_RUNTIME_MISSING,
            issues=(safe_err or f"Runtime executable missing: '{executable_name}'.",),
        )

    dlls = tuple(sorted(p.name for p in rt_dir.glob("*.dll") if p.is_file()))
    issues: list[str] = []
    supported_flags: list[str] = []
    help_text = ""

    if probe_help:
        try:
            proc = subprocess.run(
                [str(exe_path), "--help"],
                cwd=str(rt_dir),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=8,
                shell=False,
            )
            help_text = (proc.stdout or "") + "\n" + (proc.stderr or "")
            if proc.returncode != 0 and "--help" not in help_text and "usage:" not in help_text.lower():
                code = MODEL_RUNTIME_DLL_MISSING if ("dll" in help_text.lower() or proc.returncode in (-1073741515, 3221225781)) else MODEL_RUNTIME_INCOMPATIBLE
                return RuntimeInspection(
                    found=True,
                    executable_path=str(exe_path),
                    runtime_directory=str(rt_dir),
                    dll_files=dlls,
                    error_code=code,
                    issues=(f"Runtime --help exited with code {proc.returncode}: {help_text[:240].strip()}",),
                )
            for fl in _CANDIDATE_FLAGS:
                if fl in help_text:
                    supported_flags.append(fl)
        except (OSError, subprocess.TimeoutExpired) as exc:
            return RuntimeInspection(
                found=True,
                executable_path=str(exe_path),
                runtime_directory=str(rt_dir),
                dll_files=dlls,
                error_code=MODEL_RUNTIME_INCOMPATIBLE,
                issues=(f"Failed executing runtime probe: {exc}",),
            )

    return RuntimeInspection(
        found=True,
        executable_path=str(exe_path),
        runtime_directory=str(rt_dir),
        dll_files=dlls,
        supported_flags=tuple(supported_flags),
        version_output=help_text[:400].strip(),
        issues=tuple(issues),
    )
