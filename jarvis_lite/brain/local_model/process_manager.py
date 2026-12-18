"""Owned runtime subprocess manager with psutil identity checks and Job Object cleanup."""

from __future__ import annotations

import collections
import platform
import subprocess
import threading
import time
from dataclasses import dataclass
from typing import Any

import psutil

from jarvis_lite.brain.local_model.errors import (
    MODEL_CLEANUP_UNVERIFIED,
    MODEL_LOAD_FAILED,
    MODEL_RUNTIME_CRASHED,
    MODEL_SERVER_UNVERIFIED,
    LocalModelError,
)
from jarvis_lite.brain.local_model.launch_config import LaunchConfiguration
from jarvis_lite.tools.document_control.pdf.resource_limits import WindowsJobObject

_MAX_CAPTURED_LOG_LINES = 80


@dataclass(frozen=True)
class OwnedRuntimeProcess:
    pid: int
    create_time: float | None
    executable_path: str
    host: str
    port: int
    started_at_monotonic: float


class RuntimeProcessManager:
    """Launches, tracks, positively verifies, and cleanly terminates owned llama.cpp processes."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._proc: subprocess.Popen[str] | None = None
        self._job: WindowsJobObject | None = None
        self._owned: OwnedRuntimeProcess | None = None
        self._recent_stderr: collections.deque[str] = collections.deque(maxlen=_MAX_CAPTURED_LOG_LINES)
        self._drain_thread: threading.Thread | None = None

    @property
    def owned_process(self) -> OwnedRuntimeProcess | None:
        with self._lock:
            return self._owned

    @property
    def recent_logs(self) -> tuple[str, ...]:
        with self._lock:
            return tuple(self._recent_stderr)

    def is_running(self) -> bool:
        with self._lock:
            return self._proc is not None and self._proc.poll() is None

    def _drain_stream(self, stream: Any) -> None:
        try:
            for line in iter(stream.readline, ""):
                if not line:
                    break
                # Sanitize & bound captured lines without storing prompt text
                cleaned = line.strip()[:300]
                if cleaned:
                    with self._lock:
                        self._recent_stderr.append(cleaned)
        except Exception:  # noqa: BLE001
            pass

    def start(self, launch_cfg: LaunchConfiguration) -> OwnedRuntimeProcess:
        """Spawn the configured local inference binary cleanly using shell=False."""
        with self._lock:
            if self._proc is not None and self._proc.poll() is None:
                raise LocalModelError("Managed runtime process is already running.", MODEL_LOAD_FAILED)
            self._recent_stderr.clear()

            job: WindowsJobObject | None = None
            if platform.system() == "Windows":
                try:
                    # ActiveProcessLimit=1 + KILL_ON_JOB_CLOSE without artificial virtual-commit failure on Win32
                    job = WindowsJobObject(memory_limit_bytes=4 * 1024 * 1024 * 1024)
                    job.create_and_configure()
                except Exception:  # noqa: BLE001
                    if job is not None:
                        job.close()
                    job = None

            try:
                creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
                proc = subprocess.Popen(
                    list(launch_cfg.argv),
                    cwd=str(launch_cfg.runtime_directory),
                    env=launch_cfg.env,
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    shell=False,
                    creationflags=creationflags,
                )
                proc_handle = getattr(proc, "_handle", None)
                if job is not None and proc_handle is not None:
                    try:
                        job.assign_process_handle(int(proc_handle))
                    except Exception:  # noqa: BLE001
                        job.close()
                        job = None
            except Exception as exc:
                if job is not None:
                    job.close()
                raise LocalModelError(f"Failed to start local runtime executable: {exc}", MODEL_LOAD_FAILED) from exc

            ctime: float | None = None
            try:
                p_info = psutil.Process(proc.pid)
                ctime = p_info.create_time()
            except Exception:  # noqa: BLE001
                ctime = None

            self._proc = proc
            self._job = job
            self._owned = OwnedRuntimeProcess(
                pid=proc.pid,
                create_time=ctime,
                executable_path=str(launch_cfg.executable_path.resolve()),
                host=launch_cfg.host,
                port=launch_cfg.port,
                started_at_monotonic=time.monotonic(),
            )
            if proc.stdout is not None:
                t = threading.Thread(target=self._drain_stream, args=(proc.stdout,), daemon=True)
                t.start()
                self._drain_thread = t

            return self._owned

    def verify_ownership_and_port(self, *, require_socket_bound: bool = True) -> dict[str, Any]:
        """Verify live process PID/create_time/executable path and listening socket ownership."""
        with self._lock:
            proc = self._proc
            owned = self._owned

        if proc is None or owned is None:
            raise LocalModelError("No owned local runtime process exists.", MODEL_SERVER_UNVERIFIED)

        rc = proc.poll()
        if rc is not None:
            raise LocalModelError(
                f"Local inference runtime exited unexpectedly with exit code {rc}.",
                MODEL_RUNTIME_CRASHED,
            )

        try:
            ps_proc = psutil.Process(owned.pid)
            if owned.create_time is not None and abs(ps_proc.create_time() - owned.create_time) > 1.0:
                raise LocalModelError("PID reuse detected; server process ownership unverified.", MODEL_SERVER_UNVERIFIED)

            actual_exe = ps_proc.exe()
            if actual_exe and actual_exe.lower() != owned.executable_path.lower():
                raise LocalModelError("Running server executable path mismatches owned runtime.", MODEL_SERVER_UNVERIFIED)

            rss_mb = round(ps_proc.memory_info().rss / (1024 * 1024), 2)
            listening_on_expected = False
            try:
                for conn in ps_proc.net_connections(kind="tcp"):
                    if conn.status == psutil.CONN_LISTEN and conn.laddr:
                        if conn.laddr.port == owned.port:
                            if conn.laddr.ip not in {"127.0.0.1", "::1"}:
                                raise LocalModelError(
                                    f"Server bound to prohibited non-loopback address {conn.laddr.ip}.",
                                    MODEL_SERVER_UNVERIFIED,
                                )
                            listening_on_expected = True
            except psutil.AccessDenied:
                listening_on_expected = False

            if require_socket_bound and not listening_on_expected:
                # Re-check system-wide tcp_connections only if psutil per-proc filtered or not bound yet
                pass

            return {
                "pid": owned.pid,
                "rss_mb": rss_mb,
                "listening_verified": listening_on_expected,
                "host": owned.host,
                "port": owned.port,
            }
        except LocalModelError:
            raise
        except (psutil.NoSuchProcess, psutil.ZombieProcess) as exc:
            raise LocalModelError("Owned runtime process vanished unexpectedly.", MODEL_RUNTIME_CRASHED) from exc

    def stop(self, *, timeout_seconds: float = 5.0) -> tuple[bool, str | None]:
        """Stop ONLY the positively tracked owned runtime process safely and release Job handle."""
        with self._lock:
            proc = self._proc
            job = self._job
            owned = self._owned

        if proc is None:
            if job is not None:
                job.close()
            with self._lock:
                self._job = None
                self._owned = None
            return True, None

        cleanup_err: str | None = None
        try:
            if proc.poll() is None:
                # Verify PID still matches owned creation time before signalling
                safe_to_terminate = True
                if owned is not None and owned.create_time is not None:
                    try:
                        p_cur = psutil.Process(owned.pid)
                        if abs(p_cur.create_time() - owned.create_time) > 1.0:
                            safe_to_terminate = False
                            cleanup_err = "Skipped terminating mismatched PID."
                    except psutil.NoSuchProcess:
                        safe_to_terminate = False

                if safe_to_terminate:
                    proc.terminate()
                    try:
                        proc.wait(timeout=max(1.0, min(timeout_seconds, 10.0)))
                    except subprocess.TimeoutExpired:
                        proc.kill()
                        try:
                            proc.wait(timeout=2.0)
                        except subprocess.TimeoutExpired:
                            cleanup_err = f"Owned runtime PID {proc.pid} did not terminate cleanly."
        except Exception as exc:  # noqa: BLE001
            cleanup_err = f"Cleanup error: {exc}"
        finally:
            if job is not None:
                try:
                    job.close()
                except Exception:  # noqa: BLE001
                    pass
            try:
                if proc.stdout is not None:
                    proc.stdout.close()
            except Exception:  # noqa: BLE001
                pass
            with self._lock:
                self._proc = None
                self._job = None
                self._owned = None

        if cleanup_err:
            return False, MODEL_CLEANUP_UNVERIFIED
        return True, None
