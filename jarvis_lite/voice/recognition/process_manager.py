"""Short-lived owned whisper-cli subprocess runner with Job Object, cancellation, and RSS monitoring."""

from __future__ import annotations

import collections
import platform
import subprocess
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import psutil

from jarvis_lite.core.resource_budget import MIB
from jarvis_lite.tools.document_control.pdf.resource_limits import WindowsJobObject
from jarvis_lite.voice.capture_session import is_cancel_triggered
from jarvis_lite.voice.recognition.errors import SttError
from jarvis_lite.voice.recognition.whisper_cli import WhisperCliInvocation


@dataclass(frozen=True)
class SubprocessExecutionResult:
    returncode: int
    duration_ms: float
    peak_rss_mb: float | None
    cpu_percent: float | None
    stdout_tail: tuple[str, ...]
    stderr_tail: tuple[str, ...]


class WhisperSubprocessRunner:
    """Executes bounded single-invocation whisper-cli.exe processes and cleans up safely."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._active_proc: subprocess.Popen[bytes] | None = None
        self._active_pid: int | None = None
        self._active_create_time: float | None = None
        self._active_exe: str | None = None
        self._cancelled = False

    def _drain_stream(self, stream: Any, sink: collections.deque[str]) -> None:
        try:
            while True:
                line = stream.readline(1024)
                if not line:
                    break
                text = line.decode("utf-8", errors="replace").strip()[:240]
                if text:
                    sink.append(text)
        except Exception:  # noqa: BLE001
            pass

    def cancel_active(self, *, cleanup_timeout_seconds: float = 5.0) -> bool:
        """Terminate only the positively verified active owned whisper-cli process."""
        with self._lock:
            self._cancelled = True
            proc = self._active_proc
            pid = self._active_pid
            ctime = self._active_create_time
            exe = self._active_exe

        if proc is None or pid is None:
            return False

        try:
            p = psutil.Process(pid)
            if ctime is not None and abs(p.create_time() - ctime) > 1.0:
                return False
            if exe and Path(p.exe()).name.lower() != Path(exe).name.lower():
                return False
            proc.terminate()
            try:
                proc.wait(timeout=max(1.0, cleanup_timeout_seconds))
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=2.0)
            return True
        except Exception:  # noqa: BLE001
            return False

    def run(
        self,
        invocation: WhisperCliInvocation,
        *,
        timeout_seconds: float,
        cleanup_timeout_seconds: float = 5.0,
        cancel_token: Any = None,
    ) -> SubprocessExecutionResult:
        """Launch whisper-cli.exe with shell=False, Job Object cap, and monotonic timeout."""
        stdout_buf: collections.deque[str] = collections.deque(maxlen=40)
        stderr_buf: collections.deque[str] = collections.deque(maxlen=60)
        job: WindowsJobObject | None = None

        if platform.system() == "Windows":
            try:
                job = WindowsJobObject(memory_limit_bytes=2 * 1024 * 1024 * 1024)
                job.create_and_configure()
            except Exception:  # noqa: BLE001
                if job is not None:
                    job.close()
                job = None

        t_start = time.perf_counter()
        deadline = time.monotonic() + max(0.05, float(timeout_seconds))
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        self._cancelled = False

        try:
            proc = subprocess.Popen(
                list(invocation.argv),
                cwd=str(invocation.cwd),
                env=invocation.env,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                shell=False,
                creationflags=creationflags,
            )
        except OSError as exc:
            if job is not None:
                job.close()
            raise SttError("STT_PROCESS_START_FAILED", f"Failed to launch whisper-cli.exe: {exc}") from exc

        ps_proc: psutil.Process | None = None
        try:
            ps_proc = psutil.Process(proc.pid)
            ctime = ps_proc.create_time()
            ps_proc.cpu_percent(interval=None)
        except Exception:  # noqa: BLE001
            ps_proc = None
            ctime = None

        with self._lock:
            self._active_proc = proc
            self._active_pid = proc.pid
            self._active_create_time = ctime
            self._active_exe = str(invocation.executable_path)

        if job is not None:
            try:
                job.assign_process_handle(int(proc._handle))  # type: ignore[attr-defined]
            except Exception:  # noqa: BLE001
                pass

        t_out = threading.Thread(target=self._drain_stream, args=(proc.stdout, stdout_buf), daemon=True)
        t_err = threading.Thread(target=self._drain_stream, args=(proc.stderr, stderr_buf), daemon=True)
        t_out.start()
        t_err.start()

        peak_rss_mb: float | None = None
        last_cpu_pct: float | None = None
        try:
            while proc.poll() is None:
                if ps_proc is not None:
                    try:
                        rss = ps_proc.memory_info().rss / MIB
                        if peak_rss_mb is None or rss > peak_rss_mb:
                            peak_rss_mb = round(rss, 2)
                        last_cpu_pct = round(float(ps_proc.cpu_percent(interval=None)), 2)
                    except (psutil.NoSuchProcess, psutil.AccessDenied):
                        pass

                if self._cancelled or is_cancel_triggered(cancel_token):
                    self.cancel_active(cleanup_timeout_seconds=cleanup_timeout_seconds)
                    raise SttError("STT_CANCELLED", "Offline speech recognition cancelled; subprocess terminated.")

                if time.monotonic() >= deadline:
                    self.cancel_active(cleanup_timeout_seconds=cleanup_timeout_seconds)
                    raise SttError(
                        "STT_TIMEOUT",
                        f"Offline speech recognition exceeded {timeout_seconds:.1f}s timeout; subprocess terminated.",
                    )
                time.sleep(0.05)

            ret = int(proc.returncode if proc.returncode is not None else -1)
            t_out.join(timeout=1.0)
            t_err.join(timeout=1.0)
            elapsed_ms = (time.perf_counter() - t_start) * 1000.0
            if ret != 0:
                tail = "; ".join(list(stderr_buf)[-3:])
                raise SttError(
                    "STT_PROCESSING_FAILED",
                    f"whisper-cli exited cleanly with error code {ret}: {tail or 'no diagnostic detail'}",
                )
            return SubprocessExecutionResult(
                returncode=ret,
                duration_ms=round(elapsed_ms, 2),
                peak_rss_mb=peak_rss_mb,
                cpu_percent=last_cpu_pct,
                stdout_tail=tuple(stdout_buf),
                stderr_tail=tuple(stderr_buf),
            )
        finally:
            with self._lock:
                self._active_proc = None
                self._active_pid = None
                self._active_create_time = None
                self._active_exe = None
            if proc.poll() is None:
                try:
                    proc.kill()
                    proc.wait(timeout=2.0)
                except Exception:  # noqa: BLE001
                    pass
            if job is not None:
                job.close()
