"""Tests for Part 7.5 deterministic language-aware fallback policy."""

from __future__ import annotations

from pathlib import Path

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.voice.synthesis.fallback_policy import FallbackPolicyCoordinator
from jarvis_lite.voice.synthesis.provider_qualification import (
    ProviderQualificationRecord,
    QualificationState,
)


def _rec(pid: str, langs: tuple[str, ...], state: QualificationState) -> ProviderQualificationRecord:
    return ProviderQualificationRecord(
        provider_id=pid,
        implementation_status="IMPLEMENTED",
        dependency_status="SATISFIED",
        asset_integrity_status="VERIFIED",
        supported_languages=langs,
        verified_languages=langs,
        verified_voice_ids=(),
        listening_evidence="VERIFICATION_PENDING",
        semantic_integrity_status="PASSED",
        performance_evidence="VERIFIED",
        interruption_status="VERIFIED",
        resource_status="LOW",
        privacy_status="OFFLINE_PRIVATE",
        qualification_status=state,
        evidence_fingerprint="fp",
    )


def test_sapi_hindi_blocked_cleanly_and_falls_back_to_text_only() -> None:
    root = Path(__file__).resolve().parents[1]
    cfg = ConfigurationManager(project_root=root).load().config
    fb = FallbackPolicyCoordinator(config=cfg)
    records = {
        "kokoro_onnx": _rec("kokoro_onnx", ("en-gb", "hi-in"), QualificationState.INCOMPATIBLE),
        "windows_sapi": _rec("windows_sapi", ("en-us",), QualificationState.QUALIFIED_WITH_LIMITATIONS),
        "text_only": _rec("text_only", ("en", "hi", "hinglish"), QualificationState.QUALIFIED),
    }

    hi_dec = fb.select_provider(requested_language="hi-in", records=records)
    assert hi_dec.selected_provider == "text_only"
    assert hi_dec.text_only_fallback is True

    en_dec = fb.select_provider(requested_language="en-us", records=records)
    assert en_dec.selected_provider == "windows_sapi"

    partial_dec = fb.select_provider(requested_language="en-us", records=records, partial_playback_started=True)
    assert partial_dec.selected_provider == "text_only"
