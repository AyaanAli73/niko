"""Unit tests for cooperative request cancellation registry and pre-generation abort."""

from __future__ import annotations

import threading
from pathlib import Path

from jarvis_lite.brain.local_model.cancellation import InferenceCancellationRegistry
from jarvis_lite.brain.local_model.errors import MODEL_CANCELLED
from jarvis_lite.brain.local_model.inference_service import LocalModelService
from jarvis_lite.brain.local_model.models import GenerationMode, InferenceRequest
from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.config.paths import resolve_project_root


def test_cancellation_registry_cancels_specific_and_all() -> None:
    reg = InferenceCancellationRegistry()
    e1 = reg.register("req-1")
    e2 = reg.register("req-2")
    assert reg.cancel("req-1") is True
    assert e1.is_set() and not e2.is_set()
    assert reg.cancel_all() == 2
    assert e2.is_set()
    reg.unregister("req-1")
    assert reg.cancel("req-1") is False


def test_service_generate_honors_cancelled_token_without_loading(tmp_path: Path) -> None:
    cfg = ConfigurationManager(project_root=resolve_project_root()).load(runtime_overrides={"ai": {"enabled": True}}).config
    svc = LocalModelService(config=cfg, project_root=tmp_path)
    ev = threading.Event()
    ev.set()

    res = svc.generate(
        InferenceRequest(
            request_id="req-cancel-pre",
            input_text="Hello JARVIS",
            generation_mode=GenerationMode.CHAT_PREVIEW,
            cancellation_token=ev,
        )
    )
    assert res.status == "CANCELLED"
    assert res.error_code == MODEL_CANCELLED
    assert res.tool_execution_performed is False
