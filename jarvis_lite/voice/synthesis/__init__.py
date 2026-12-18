"""Phase 07 Part 7.1 offline neural TTS (Kokoro 82M ONNX CPU) & Windows SAPI fallback."""

from jarvis_lite.voice.synthesis.asset_manager import (
    TtsAssetPrepPlan,
    TtsAssetVerificationReport,
    import_offline_tts_assets,
    load_tts_manifest,
    plan_tts_asset_preparation,
    validate_kokoro_voice_bin,
    verify_tts_assets,
)
from jarvis_lite.voice.synthesis.diagnostics import collect_tts_diagnostics
from jarvis_lite.voice.synthesis.errors import TTS_ERROR_CODES, TtsError
from jarvis_lite.voice.synthesis.fallback_policy import (
    FallbackDecision,
    FallbackPolicyCoordinator,
)
from jarvis_lite.voice.synthesis.kokoro_provider import (
    BaseTtsProvider,
    KokoroOnnxProvider,
    TextOnlyProvider,
)
from jarvis_lite.voice.synthesis.language_policy import (
    canonicalize_tts_language,
    contains_devanagari,
    validate_plain_tts_text,
)
from jarvis_lite.voice.synthesis.models import (
    SpeechRequest,
    SpeechResult,
    SpeechWaveform,
    TtsProviderDescriptor,
    TtsProviderState,
    TtsSynthesisStatus,
)
from jarvis_lite.voice.synthesis.onnx_session import (
    DirectKokoroOnnxSession,
    probe_onnxruntime_tts_dependencies,
)
from jarvis_lite.voice.synthesis.phonemizer import (
    DualFrontendPhonemizer,
    PhonemeSequence,
    probe_phonemizer_dependencies,
    tokenize_phonemes_to_kokoro_ids,
)
from jarvis_lite.voice.synthesis.piper_provider import (
    PiperSpeechProvider,
    probe_piper_dependencies,
    verify_piper_assets,
)
from jarvis_lite.voice.synthesis.provider_qualification import (
    ProviderQualificationRecord,
    ProviderQualificationRegistry,
    QualificationState,
)
from jarvis_lite.voice.synthesis.provider_registry import TtsProviderRegistry
from jarvis_lite.voice.synthesis.resource_policy import (
    TtsResourceReservation,
    acquire_tts_worker_resources,
)
from jarvis_lite.voice.synthesis.sapi_provider import (
    SapiVoiceInfo,
    WindowsSapiProvider,
    probe_sapi_availability,
)
from jarvis_lite.voice.synthesis.voice_registry import VoicePreset, VoicePresetRegistry
from jarvis_lite.voice.synthesis.waveform_validation import (
    export_tts_wav,
    validate_and_pack_waveform,
    validate_pcm16_waveform,
)

__all__ = [
    "TTS_ERROR_CODES",
    "BaseTtsProvider",
    "DirectKokoroOnnxSession",
    "DualFrontendPhonemizer",
    "KokoroOnnxProvider",
    "PhonemeSequence",
    "SapiVoiceInfo",
    "SpeechRequest",
    "SpeechResult",
    "SpeechWaveform",
    "TextOnlyProvider",
    "TtsAssetPrepPlan",
    "TtsAssetVerificationReport",
    "TtsError",
    "TtsProviderDescriptor",
    "TtsProviderRegistry",
    "PiperSpeechProvider",
    "probe_piper_dependencies",
    "verify_piper_assets",
    "ProviderQualificationRecord",
    "ProviderQualificationRegistry",
    "QualificationState",
    "FallbackDecision",
    "FallbackPolicyCoordinator",
    "TtsProviderState",
    "TtsResourceReservation",
    "TtsSynthesisStatus",
    "VoicePreset",
    "VoicePresetRegistry",
    "WindowsSapiProvider",
    "acquire_tts_worker_resources",
    "canonicalize_tts_language",
    "collect_tts_diagnostics",
    "contains_devanagari",
    "export_tts_wav",
    "import_offline_tts_assets",
    "load_tts_manifest",
    "plan_tts_asset_preparation",
    "probe_onnxruntime_tts_dependencies",
    "probe_phonemizer_dependencies",
    "probe_sapi_availability",
    "tokenize_phonemes_to_kokoro_ids",
    "validate_and_pack_waveform",
    "validate_kokoro_voice_bin",
    "validate_pcm16_waveform",
    "validate_plain_tts_text",
    "verify_tts_assets",
]
