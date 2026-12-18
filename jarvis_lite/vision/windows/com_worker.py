"""Dedicated Multithreaded Apartment (MTA) COM worker for Windows UI Automation."""

from __future__ import annotations

import queue
import threading
from concurrent.futures import Future
from typing import Any, Callable


class UiaComWorker:
    """Owns a single COM MTA thread so UIA objects never cross apartment boundaries."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._queue: queue.Queue[tuple[Callable[[Any], Any], Future[Any]] | None] = queue.Queue(maxsize=4)
        self._thread: threading.Thread | None = None
        self._shutdown = False

    def _ensure_started(self) -> None:
        with self._lock:
            if self._shutdown:
                raise RuntimeError("UIA COM worker is shut down.")
            if self._thread is None or not self._thread.is_alive():
                self._thread = threading.Thread(
                    target=self._run_loop,
                    name="jarvis-uia-com-worker",
                    daemon=True,
                )
                self._thread.start()

    def _run_loop(self) -> None:
        import comtypes
        import comtypes.client

        comtypes.CoInitializeEx(comtypes.COINIT_MULTITHREADED)
        uia_client = None
        try:
            mod = comtypes.client.GetModule("UIAutomationCore.dll")
            uia_client = comtypes.CoCreateInstance(
                mod.CUIAutomation._reg_clsid_,
                interface=mod.IUIAutomation,
                clsctx=comtypes.CLSCTX_INPROC_SERVER,
            )
            while True:
                item = self._queue.get()
                if item is None:
                    break
                fn, fut = item
                if fut.set_running_or_notify_cancel():
                    try:
                        res = fn(uia_client)
                        fut.set_result(res)
                    except Exception as exc:  # noqa: BLE001
                        fut.set_exception(exc)
        finally:
            uia_client = None
            comtypes.CoUninitialize()

    def submit(self, fn: Callable[[Any], Any], *, timeout_seconds: float = 5.0) -> Any:
        self._ensure_started()
        fut: Future[Any] = Future()
        try:
            self._queue.put((fn, fut), timeout=0.5)
        except queue.Full as exc:
            raise TimeoutError("UIA COM worker queue is busy.") from exc
        return fut.result(timeout=max(0.2, float(timeout_seconds)))

    def is_alive(self) -> bool:
        with self._lock:
            return self._thread is not None and self._thread.is_alive()

    def shutdown(self) -> None:
        with self._lock:
            self._shutdown = True
            th = self._thread
        if th is not None and th.is_alive():
            try:
                self._queue.put_nowait(None)
            except queue.Full:
                pass
            th.join(timeout=1.5)
