"""Loopback server orchestration coordinating startup, ownership, health polling, and teardown."""

from __future__ import annotations

import threading
import time
from typing import Any

from jarvis_lite.brain.local_model.errors import (
    MODEL_CANCELLED,
    MODEL_LOAD_FAILED,
    MODEL_SERVER_UNVERIFIED,
    MODEL_STARTUP_TIMEOUT,
    LocalModelError,
)
from jarvis_lite.brain.local_model.launch_config import LaunchConfiguration
from jarvis_lite.brain.local_model.local_client import LocalInferenceClient
from jarvis_lite.brain.local_model.process_manager import OwnedRuntimeProcess, RuntimeProcessManager


class LocalServerManager:
    """Starts owned llama-server, verifies ownership + /health + /v1/models, and exposes LocalInferenceClient."""

    def __init__(self, *, process_manager: RuntimeProcessManager | None = None) -> None:
        self._pm = process_manager or RuntimeProcessManager()
        self._client: LocalInferenceClient | None = None
        self._owned: OwnedRuntimeProcess | None = None

    @property
    def process_manager(self) -> RuntimeProcessManager:
        return self._pm

    @property
    def client(self) -> LocalInferenceClient | None:
        return self._client

    def start_and_wait_ready(
        self,
        launch_cfg: LaunchConfiguration,
        *,
        startup_timeout_seconds: float = 60.0,
        connection_timeout_seconds: float = 3.0,
        cancellation_token: threading.Event | None = None,
    ) -> dict[str, Any]:
        """Start owned llama-server and poll /health cleanly until model is loaded and verified."""
        t0 = time.monotonic()
        deadline = t0 + max(5.0, startup_timeout_seconds)

        if cancellation_token is not None and cancellation_token.is_set():
            raise LocalModelError("Model startup cancelled before process spawn.", MODEL_CANCELLED)

        owned = self._pm.start(launch_cfg)
        self._owned = owned
        client = LocalInferenceClient(
            host=launch_cfg.host,
            port=launch_cfg.port,
            api_token=launch_cfg.api_token,
            connect_timeout=connection_timeout_seconds,
        )
        self._client = client

        proc_obs: dict[str, Any] = {}
        try:
            while True:
                if cancellation_token is not None and cancellation_token.is_set():
                    raise LocalModelError("Model startup cancelled during server loading.", MODEL_CANCELLED)
                if time.monotonic() > deadline:
                    raise LocalModelError(
                        f"Local server did not become ready within {startup_timeout_seconds}s.",
                        MODEL_STARTUP_TIMEOUT,
                    )

                proc_obs = self._pm.verify_ownership_and_port(require_socket_bound=False)
                try:
                    status, hdata = client.check_health(timeout_seconds=min(2.0, max(0.5, deadline - time.monotonic())))
                    if status == 200:
                        st_val = str(hdata.get("status", "ok")).lower()
                        if st_val == "ok":
                            break
                    elif status == 503:
                        pass  # llama-server still loading GGUF weights
                except LocalModelError as exc:
                    if exc.error_code == MODEL_SERVER_UNVERIFIED or exc.error_code == "MODEL_AUTHENTICATION_FAILED":
                        raise
                time.sleep(0.15)

            # Final positive ownership verification with socket bound + model metadata confirmation
            proc_obs = self._pm.verify_ownership_and_port(require_socket_bound=True)
            m_status, m_data = client.get_models(timeout_seconds=3.0)
            model_ids: list[str] = []
            if m_status == 200 and isinstance(m_data.get("data"), list):
                model_ids = [str(item.get("id", "")) for item in m_data["data"] if isinstance(item, dict)]

            return {
                "startup_duration_ms": round((time.monotonic() - t0) * 1000.0, 2),
                "process": proc_obs,
                "reported_models": model_ids,
                "endpoint": client.endpoint_summary,
            }
        except Exception:
            self.stop(timeout_seconds=5.0)
            raise

    def verify_still_ready(self) -> dict[str, Any]:
        if self._client is None:
            raise LocalModelError("Local inference client is not initialized.", MODEL_LOAD_FAILED)
        obs = self._pm.verify_ownership_and_port(require_socket_bound=True)
        status, hdata = self._client.check_health(timeout_seconds=2.0)
        if status != 200 or str(hdata.get("status", "ok")).lower() != "ok":
            raise LocalModelError("Local server health endpoint is not ready.", MODEL_LOAD_FAILED)
        return obs

    def stop(self, *, timeout_seconds: float = 5.0) -> tuple[bool, str | None]:
        self._client = None
        self._owned = None
        return self._pm.stop(timeout_seconds=timeout_seconds)
