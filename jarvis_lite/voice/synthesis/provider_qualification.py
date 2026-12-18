"""Provider qualification registry binding language, asset, semantic, & listening evidence."""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass
from enum import Enum
from pathlib import Path
from typing import Any

from jarvis_lite.config.schema import JarvisConfig
from jarvis_lite.voice.synthesis.provider_registry import TtsProviderRegistry


class QualificationState(str, Enum):
    QUALIFIED = "QUALIFIED"
    QUALIFIED_WITH_LIMITATIONS = "QUALIFIED_WITH_LIMITATIONS"
    VERIFICATION_PENDING = "VERIFICATION_PENDING"
    RESOURCE_BLOCKED = "RESOURCE_BLOCKED"
    INCOMPATIBLE = "INCOMPATIBLE"
    FAILED = "FAILED"
    DISABLED = "DISABLED"


@dataclass(frozen=True)
class ProviderQualificationRecord:
    provider_id: str
    implementation_status: str
    dependency_status: str
    asset_integrity_status: str
    supported_languages: tuple[str, ...]
    verified_languages: tuple[str, ...]
    verified_voice_ids: tuple[str, ...]
    listening_evidence: str
    semantic_integrity_status: str
    performance_evidence: str
    interruption_status: str
    resource_status: str
    privacy_status: str
    qualification_status: QualificationState
    evidence_fingerprint: str

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["qualification_status"] = self.qualification_status.value
        d["supported_languages"] = list(self.supported_languages)
        d["verified_languages"] = list(self.verified_languages)
        d["verified_voice_ids"] = list(self.verified_voice_ids)
        return d


def compute_tts_evidence_fingerprint(*, config: JarvisConfig, project_root: Path) -> str:
    payload = {
        "provider": config.voice.tts.provider,
        "primary": config.voice.tts.primary_provider,
        "fallback": config.voice.tts.fallback_provider,
        "english_preset": config.voice.tts.english_preset,
        "hindi_preset": config.voice.tts.hindi_preset,
        "speed": round(float(config.voice.tts.speed), 3),
        "cs_strategy": config.voice.tts.code_switching.strategy,
        "piper_enabled": config.voice.tts.piper.enabled,
        "piper_model": config.voice.tts.piper.model_path,
        "root_name": Path(project_root).name,
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode("utf-8")).hexdigest()[:16]


class ProviderQualificationRegistry:
    """Evaluates and returns language-aware qualification records for all TTS providers."""

    def __init__(self, *, config: JarvisConfig, project_root: Path) -> None:
        self._config = config
        self._project_root = Path(project_root).resolve()
        self._prov_registry = TtsProviderRegistry(config=config, project_root=self._project_root)

    def build_records(
        self,
        *,
        human_listening_verified: bool = False,
        semantic_passed: bool = True,
        interruption_passed: bool = True,
        kokoro_perf_verified: bool = True,
    ) -> dict[str, ProviderQualificationRecord]:
        fp = compute_tts_evidence_fingerprint(config=self._config, project_root=self._project_root)
        descriptors = {d.provider_id: d for d in self._prov_registry.list_providers()}
        records: dict[str, ProviderQualificationRecord] = {}

        # 1. Kokoro ONNX
        kd = descriptors["kokoro_onnx"]
        if not kd.dependencies_satisfied:
            k_state = QualificationState.INCOMPATIBLE
        elif not kd.asset_verified:
            k_state = QualificationState.VERIFICATION_PENDING
        elif not human_listening_verified:
            k_state = QualificationState.VERIFICATION_PENDING
        elif semantic_passed and interruption_passed and kokoro_perf_verified:
            k_state = QualificationState.QUALIFIED
        else:
            k_state = QualificationState.QUALIFIED_WITH_LIMITATIONS

        records["kokoro_onnx"] = ProviderQualificationRecord(
            provider_id="kokoro_onnx",
            implementation_status="IMPLEMENTED",
            dependency_status="SATISFIED" if kd.dependencies_satisfied else "MISSING",
            asset_integrity_status="VERIFIED" if kd.asset_verified else "UNVERIFIED",
            supported_languages=kd.supported_languages,
            verified_languages=("en-gb", "hi-in") if kd.asset_verified else (),
            verified_voice_ids=("bm_george", "hm_omega") if kd.asset_verified else (),
            listening_evidence="HUMAN_VERIFIED" if human_listening_verified else "VERIFICATION_PENDING",
            semantic_integrity_status="PASSED" if semantic_passed else "FAILED",
            performance_evidence="VERIFIED" if kokoro_perf_verified else "PENDING",
            interruption_status="VERIFIED" if interruption_passed else "PENDING",
            resource_status="ADMITTED_BALANCED",
            privacy_status="OFFLINE_PRIVATE",
            qualification_status=k_state,
            evidence_fingerprint=fp,
        )

        # 2. Windows SAPI
        sd = descriptors["windows_sapi"]
        sapi_en_ok = "en-us" in sd.supported_languages or "en-gb" in sd.supported_languages
        sapi_hi_ok = "hi-in" in sd.supported_languages
        if not sd.dependencies_satisfied or not sapi_en_ok:
            s_state = QualificationState.INCOMPATIBLE
        elif not sapi_hi_ok:
            s_state = QualificationState.QUALIFIED_WITH_LIMITATIONS
        else:
            s_state = QualificationState.QUALIFIED if human_listening_verified else QualificationState.VERIFICATION_PENDING

        records["windows_sapi"] = ProviderQualificationRecord(
            provider_id="windows_sapi",
            implementation_status="IMPLEMENTED",
            dependency_status="SATISFIED" if sd.dependencies_satisfied else "MISSING",
            asset_integrity_status="OS_DESKTOP_VOICES",
            supported_languages=sd.supported_languages,
            verified_languages=sd.supported_languages,
            verified_voice_ids=("Microsoft David Desktop", "Microsoft Zira Desktop") if sapi_en_ok else (),
            listening_evidence="HUMAN_VERIFIED" if human_listening_verified else "OS_VOICE_VERIFICATION_PENDING",
            semantic_integrity_status="PASSED" if semantic_passed else "FAILED",
            performance_evidence="VERIFIED",
            interruption_status="VERIFIED" if interruption_passed else "PENDING",
            resource_status="LOW_MEMORY",
            privacy_status="OFFLINE_PRIVATE",
            qualification_status=s_state,
            evidence_fingerprint=fp,
        )

        # 3. Optional Piper
        pd = descriptors.get("piper")
        if pd is not None:
            p_cfg = self._config.voice.tts.piper
            if not p_cfg.enabled:
                p_state = QualificationState.DISABLED
            elif not pd.dependencies_satisfied:
                p_state = QualificationState.INCOMPATIBLE
            elif not pd.asset_verified:
                p_state = QualificationState.VERIFICATION_PENDING
            else:
                p_state = QualificationState.QUALIFIED if human_listening_verified else QualificationState.VERIFICATION_PENDING
            records["piper"] = ProviderQualificationRecord(
                provider_id="piper",
                implementation_status="IMPLEMENTED",
                dependency_status="SATISFIED" if pd.dependencies_satisfied else "OPTIONAL_NOT_INSTALLED",
                asset_integrity_status="VERIFIED" if pd.asset_verified else "NOT_CONFIGURED",
                supported_languages=pd.supported_languages,
                verified_languages=pd.supported_languages if pd.asset_verified else (),
                verified_voice_ids=(),
                listening_evidence="HUMAN_VERIFIED" if (p_cfg.enabled and human_listening_verified) else "NOT_APPLICABLE",
                semantic_integrity_status="PASSED" if semantic_passed else "FAILED",
                performance_evidence="NOT_EVALUATED",
                interruption_status="VERIFIED" if interruption_passed else "PENDING",
                resource_status="CPU_ONLY",
                privacy_status="OFFLINE_PRIVATE",
                qualification_status=p_state,
                evidence_fingerprint=fp,
            )

        # 4. Text-only fallback
        records["text_only"] = ProviderQualificationRecord(
            provider_id="text_only",
            implementation_status="IMPLEMENTED",
            dependency_status="BUILTIN",
            asset_integrity_status="BUILTIN",
            supported_languages=("en", "hi", "hinglish"),
            verified_languages=("en", "hi", "hinglish"),
            verified_voice_ids=("text_only",),
            listening_evidence="NOT_APPLICABLE",
            semantic_integrity_status="PASSED",
            performance_evidence="BUILTIN",
            interruption_status="BUILTIN",
            resource_status="MINIMAL",
            privacy_status="OFFLINE_PRIVATE",
            qualification_status=QualificationState.QUALIFIED,
            evidence_fingerprint=fp,
        )
        return records
