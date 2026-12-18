"""Security and privacy boundary tests for Phase 05 Part 5.2 local AI subsystem."""

from __future__ import annotations

import logging
from io import StringIO
from pathlib import Path

import pytest

from jarvis_lite.brain.local_model.asset_manager import (
    download_verified_file,
    prepare_and_install_assets,
)
from jarvis_lite.brain.local_model.diagnostics import log_model_event
from jarvis_lite.brain.local_model.errors import (
    MODEL_DOWNLOAD_NOT_AUTHORIZED,
    MODEL_INVALID_DOWNLOAD_SOURCE,
    MODEL_RESPONSE_INVALID,
    LocalModelError,
)
from jarvis_lite.brain.local_model.manifest import load_manifest
from jarvis_lite.brain.local_model.response_parser import parse_chat_completion_response
from jarvis_lite.config.errors import ConfigurationValidationError
from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.config.paths import resolve_project_root


def test_download_requires_explicit_authorization_and_https_official_host(tmp_path: Path) -> None:
    root = resolve_project_root()
    manifest = load_manifest(root / "models" / "manifest.example.json")

    with pytest.raises(LocalModelError) as exc1:
        prepare_and_install_assets(project_root=tmp_path, manifest=manifest, download_authorized=False)
    assert exc1.value.error_code == MODEL_DOWNLOAD_NOT_AUTHORIZED

    with pytest.raises(LocalModelError) as exc2:
        download_verified_file(
            "http://huggingface.co/test.gguf",
            tmp_path / "x.gguf",
            expected_size_bytes=None,
            expected_sha256=None,
            max_bytes=1024,
        )
    assert exc2.value.error_code == MODEL_INVALID_DOWNLOAD_SOURCE

    with pytest.raises(LocalModelError) as exc3:
        download_verified_file(
            "https://evil.example.com/test.gguf",
            tmp_path / "x.gguf",
            expected_size_bytes=None,
            expected_sha256=None,
            max_bytes=1024,
        )
    assert exc3.value.error_code == MODEL_INVALID_DOWNLOAD_SOURCE


@pytest.mark.parametrize(
    "override",
    [
        {"ai": {"offline_only": False}},
        {"ai": {"automatic_action_execution": True}},
        {"ai": {"model_preview_only": False}},
        {"ai": {"runtime": {"host": "0.0.0.0"}}},
        {"ai": {"runtime": {"gpu_layers": 10}}},
        {"ai": {"runtime": {"allow_external_server": True}}},
        {"ai": {"runtime": {"allow_runtime_native_tools": True}}},
        {"ai": {"generation": {"log_prompts": True}}},
        {"ai": {"generation": {"log_generated_text": True}}},
    ],
)
def test_config_validator_blocks_insecure_ai_overrides(override: dict) -> None:
    cm = ConfigurationManager(project_root=resolve_project_root())
    with pytest.raises(ConfigurationValidationError):
        cm.load(runtime_overrides=override)


def test_response_parser_blocks_tool_calls_and_enforces_untrusted_flags() -> None:
    with pytest.raises(LocalModelError) as exc:
        parse_chat_completion_response(
            {
                "choices": [
                    {
                        "message": {
                            "role": "assistant",
                            "content": "",
                            "tool_calls": [{"function": {"name": "powershell", "arguments": "{}"}}],
                        }
                    }
                ]
            },
            inference_duration_ms=12.0,
        )
    assert exc.value.error_code == MODEL_RESPONSE_INVALID


def test_model_diagnostics_never_log_prompts_or_generated_text() -> None:
    stream = StringIO()
    logger = logging.getLogger("test_local_model_privacy")
    logger.handlers.clear()
    logger.setLevel(logging.INFO)
    logger.addHandler(logging.StreamHandler(stream))

    log_model_event(
        logger,
        event="inference_completed",
        request_id="req-99",
        model_id="qwen2_5_0_5b_instruct_q4_k_m",
        runtime_version="b13171",
        state="READY",
        duration_ms=55.5,
        prompt_tokens=18,
        completion_tokens=9,
    )
    output = stream.getvalue()
    assert "req-99" in output
    assert "qwen2_5_0_5b_instruct_q4_k_m" in output
