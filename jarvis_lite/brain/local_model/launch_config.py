"""Trusted llama.cpp argument construction, loopback port allocation, and env sanitization."""

from __future__ import annotations

import os
import secrets
import socket
from dataclasses import dataclass
from pathlib import Path

from jarvis_lite.brain.local_model.errors import (
    MODEL_PORT_COLLISION,
    MODEL_SERVER_UNVERIFIED,
    LocalModelError,
)
from jarvis_lite.brain.local_model.models import CpuProfileSettings, RuntimeInspection

_BLOCKED_ENV_PREFIXES = ("LLAMA_ARG_", "OPENAI_", "HF_", "ANTHROPIC_", "GEMINI_")
_BLOCKED_ENV_KEYS = frozenset(
    {
        "HTTP_PROXY",
        "HTTPS_PROXY",
        "ALL_PROXY",
        "http_proxy",
        "https_proxy",
        "all_proxy",
    }
)
_SAFE_WINDOWS_ENV_KEYS = (
    "SYSTEMROOT",
    "WINDIR",
    "COMSPEC",
    "TEMP",
    "TMP",
    "PATH",
    "NUMBER_OF_PROCESSORS",
    "PROCESSOR_ARCHITECTURE",
)


@dataclass(frozen=True)
class LaunchConfiguration:
    executable_path: Path
    runtime_directory: Path
    model_path: Path
    host: str
    port: int
    argv: tuple[str, ...]
    env: dict[str, str]
    api_token: str
    model_alias: str


def allocate_loopback_port(requested_port: int = 0) -> int:
    """Choose a candidate ephemeral loopback port on 127.0.0.1."""
    if requested_port != 0:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            try:
                probe.bind(("127.0.0.1", requested_port))
                return requested_port
            except OSError as exc:
                raise LocalModelError(
                    f"Requested loopback port 127.0.0.1:{requested_port} is already occupied.",
                    MODEL_PORT_COLLISION,
                ) from exc

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def sanitize_child_environment(
    *,
    runtime_directory: Path,
    api_token: str,
) -> dict[str, str]:
    """Create a minimal sanitized child environment without proxy or LLAMA_ARG overrides."""
    env: dict[str, str] = {}
    for k in _SAFE_WINDOWS_ENV_KEYS:
        val = os.environ.get(k)
        if val is not None:
            env[k] = val
    # Ensure runtime DLL directory is ahead of PATH without adding writable arbitrary user dirs
    rt_str = str(runtime_directory.resolve())
    existing_path = env.get("PATH", "")
    env["PATH"] = f"{rt_str};{existing_path}" if existing_path else rt_str
    env["NO_PROXY"] = "127.0.0.1,localhost"
    env["no_proxy"] = "127.0.0.1,localhost"
    env["LLAMA_API_KEY"] = api_token

    for k in list(env.keys()):
        if k in _BLOCKED_ENV_KEYS or any(k.upper().startswith(p) for p in _BLOCKED_ENV_PREFIXES if k != "LLAMA_API_KEY"):
            env.pop(k, None)
    return env


def build_launch_configuration(
    *,
    runtime_info: RuntimeInspection,
    model_path: Path,
    model_id: str,
    cpu_profile: CpuProfileSettings,
    host: str = "127.0.0.1",
    requested_port: int = 0,
    allow_runtime_native_tools: bool = False,
) -> LaunchConfiguration:
    """Build strictly bounded shell=False command array for loopback-only llama-server."""
    if host.strip() != "127.0.0.1":
        raise LocalModelError("Inference server host must be strictly 127.0.0.1.", MODEL_SERVER_UNVERIFIED)
    if allow_runtime_native_tools:
        raise LocalModelError("Runtime-native agent tools cannot be enabled.", MODEL_SERVER_UNVERIFIED)
    if not runtime_info.found or not runtime_info.executable_path or not runtime_info.runtime_directory:
        raise LocalModelError("Verified runtime binary is unavailable.", "MODEL_RUNTIME_MISSING")

    exe = Path(runtime_info.executable_path)
    rt_dir = Path(runtime_info.runtime_directory)
    port = allocate_loopback_port(requested_port)
    token = secrets.token_urlsafe(24)

    argv: list[str] = [str(exe)]
    if exe.name.lower() == "llama.exe":
        argv.append("serve")

    argv.extend(
        [
            "--model",
            str(model_path.resolve()),
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
            "--ctx-size",
            str(cpu_profile.context_tokens),
            "--threads",
            str(cpu_profile.threads),
            "--n-gpu-layers",
            "0",
            "--parallel",
            "1",
        ]
    )

    sup = set(runtime_info.supported_flags)
    if "--alias" in sup:
        argv.extend(["--alias", model_id])
    if "--no-webui" in sup:
        argv.append("--no-webui")
    if "--offline" in sup:
        argv.append("--offline")
    if "--log-disable" in sup:
        argv.append("--log-disable")

    env = sanitize_child_environment(runtime_directory=rt_dir, api_token=token)
    return LaunchConfiguration(
        executable_path=exe,
        runtime_directory=rt_dir,
        model_path=model_path.resolve(),
        host="127.0.0.1",
        port=port,
        argv=tuple(argv),
        env=env,
        api_token=token,
        model_alias=model_id,
    )
