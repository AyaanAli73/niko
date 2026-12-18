"""Tests for Part 7.5 optional Piper provider safety, asset validation, & startup isolation."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.config.schema import VoiceTtsPiperConfig
from jarvis_lite.voice.synthesis.errors import TtsError
from jarvis_lite.voice.synthesis.piper_provider import (
    PiperSpeechProvider,
    verify_piper_assets,
)


def test_missing_piper_disabled_by_default_and_safe(tmp_path: Path) -> None:
    root = Path(__file__).resolve().parents[1]
    cfg = ConfigurationManager(project_root=root).load().config
    assert cfg.voice.tts.piper.enabled is False
    assert cfg.voice.tts.piper.automatic_downloads is False

    prov = PiperSpeechProvider(config=cfg, project_root=root)
    with pytest.raises(TtsError) as exc:
        prov._ensure_loaded()
    assert exc.value.code == "TTS_DISABLED"


def test_piper_rejects_outside_workspace_and_invalid_config(tmp_path: Path) -> None:
    ok, msg, _ = verify_piper_assets(
        config=VoiceTtsPiperConfig(enabled=True, model_path="../outside.onnx", configuration_path="../outside.json"),
        project_root=tmp_path,
    )
    assert ok is False
    assert "workspace" in msg.lower()

    m_file = tmp_path / "voice.onnx"
    c_file = tmp_path / "voice.onnx.json"
    m_file.write_bytes(b"fake_onnx")
    c_file.write_text(json.dumps({"audio": {"sample_rate": 0}}), encoding="utf-8")
    ok2, msg2, _ = verify_piper_assets(
        config=VoiceTtsPiperConfig(enabled=True, model_path="voice.onnx", configuration_path="voice.onnx.json"),
        project_root=tmp_path,
    )
    assert ok2 is False
    assert "sample_rate" in msg2
