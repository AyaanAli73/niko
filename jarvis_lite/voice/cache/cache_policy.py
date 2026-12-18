"""Cache eligibility policy & canonical SHA-256 key derivation for static phrases."""

from __future__ import annotations

import hashlib
import json

from jarvis_lite.config.schema import VoiceTtsCacheConfig
from jarvis_lite.voice.cache.models import CacheEligibilityDecision

# Reviewed fixed static phrases only (zero personal names, paths, numbers, or confirmations).
STATIC_PHRASE_ALLOWLIST: frozenset[str] = frozenset(
    {
        "certainly, sir.",
        "of course, sir.",
        "understood, sir.",
        "sure, i can do that.",
        "request received.",
        "got it!",
        "understood.",
        "please try again.",
        "bilkul sir.",
        "ji sir.",
        "ji sir, samajh gaya.",
        "theek hai sir.",
        "samajh gaya.",
        "जी सर।",
        "बिल्कुल।",
        "ठीक है।",
        "कृपया दोबारा बताइए।",
        "अनुरोध प्राप्त हुआ।",
    }
)


def evaluate_cache_eligibility(
    text: str,
    *,
    response_kind: str = "",
    provider_id: str = "kokoro_onnx",
    privacy_status: str = "CLEAR",
    config: VoiceTtsCacheConfig | None = None,
) -> CacheEligibilityDecision:
    """Allow caching strictly for non-sensitive reviewed static phrases on PCM-capable providers."""
    if config is not None and not (config.memory_enabled or config.disk_enabled):
        return CacheEligibilityDecision(False, "Speech cache disabled by configuration.")
    if provider_id in {"windows_sapi", "text_only", ""}:
        return CacheEligibilityDecision(False, f"Provider '{provider_id}' bypasses PCM waveform cache.")
    if privacy_status != "CLEAR":
        return CacheEligibilityDecision(False, "Sensitive or redacted speech content is never cached.")
    if response_kind in {"CONFIRMATION_REQUIRED", "ERROR", "PERMISSION_DENIED"}:
        return CacheEligibilityDecision(False, f"Response kind '{response_kind}' excluded from reusable cache.")

    clean = " ".join((text or "").strip().split()).lower()
    if not clean:
        return CacheEligibilityDecision(False, "Empty speech text.")
    if config is None or config.static_phrases_only:
        if clean not in STATIC_PHRASE_ALLOWLIST:
            return CacheEligibilityDecision(False, "Dynamic or non-allowlisted phrase excluded from static cache.")
    return CacheEligibilityDecision(True, "Eligible reviewed static phrase.", static_phrase_key=clean)


def compute_speech_cache_key(
    *,
    provider_id: str,
    model_asset_digest: str,
    voice_id: str,
    language: str,
    normalized_text: str,
    phoneme_or_tokens: str = "",
    vocabulary_revision: str = "",
    lexicon_revision: str = "",
    speech_speed: float = 1.0,
    sample_rate: int = 24000,
    channels: int = 1,
    sample_format: str = "int16",
) -> str:
    """Compute canonical SHA-256 key over all waveform-affecting synthesis parameters."""
    payload = {
        "cache_schema_version": 1,
        "provider_id": provider_id,
        "model_asset_digest": model_asset_digest,
        "voice_id": voice_id,
        "language": language.lower(),
        "normalized_text": normalized_text,
        "phoneme_or_tokens": phoneme_or_tokens,
        "vocabulary_revision": vocabulary_revision,
        "lexicon_revision": lexicon_revision,
        "speech_speed": round(float(speech_speed), 3),
        "sample_rate": int(sample_rate),
        "channels": int(channels),
        "sample_format": sample_format,
    }
    blob = json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(blob).hexdigest()
