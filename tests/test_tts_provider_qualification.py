"""Tests for Part 7.5 ProviderQualificationRegistry and fingerprint binding."""

from __future__ import annotations

from pathlib import Path

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.voice.synthesis.provider_qualification import (
    ProviderQualificationRegistry,
    QualificationState,
    compute_tts_evidence_fingerprint,
)


def test_qualification_separates_languages_and_requires_human_listening() -> None:
    root = Path(__file__).resolve().parents[1]
    cfg = ConfigurationManager(project_root=root).load().config
    reg = ProviderQualificationRegistry(config=cfg, project_root=root)

    pending_records = reg.build_records(human_listening_verified=False)
    assert pending_records["kokoro_onnx"].qualification_status == QualificationState.VERIFICATION_PENDING
    assert pending_records["piper"].qualification_status == QualificationState.DISABLED
    assert pending_records["text_only"].qualification_status == QualificationState.QUALIFIED

    cfg_fast = ConfigurationManager(project_root=root).load(
        runtime_overrides={"voice": {"tts": {"speed": 1.2}}}
    ).config
    fp1 = compute_tts_evidence_fingerprint(config=cfg, project_root=root)
    fp2 = compute_tts_evidence_fingerprint(config=cfg_fast, project_root=root)
    assert fp1 != fp2
