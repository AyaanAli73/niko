"""Part 6.3 offline Whisper Tiny + whisper.cpp speech recognition subsystem."""

from jarvis_lite.voice.recognition.asset_manager import (
    download_and_install_stt_assets,
    import_offline_stt_assets,
    plan_stt_asset_preparation,
    validate_ggml_model_header,
    verify_stt_assets,
)
from jarvis_lite.voice.recognition.audio_preparation import (
    PreparedAudioInput,
    validate_and_prepare_audio,
)
from jarvis_lite.voice.recognition.diagnostics import (
    collect_stt_diagnostics,
    collect_stt_providers_diagnostics,
)
from jarvis_lite.voice.recognition.errors import STT_ERROR_CODES, SttError
from jarvis_lite.voice.recognition.fallback_policy import (
    FallbackDecision,
    detect_critical_provider_conflict,
    evaluate_provider_fallback,
)
from jarvis_lite.voice.recognition.language_policy import (
    ALLOWED_STT_LANGUAGES,
    LANGUAGE_LABELS,
    validate_requested_language,
)
from jarvis_lite.voice.recognition.manifest import (
    load_speech_manifest,
    load_stt_local_receipt,
    save_stt_local_receipt,
)
from jarvis_lite.voice.recognition.models import (
    RecognitionMetrics,
    RecognitionRequest,
    SpeechModelManifest,
    SttAssetPrepPlan,
    SttAssetVerificationReport,
    SttLifecycleState,
    SttLocalReceipt,
    TranscriptResult,
    TranscriptSegment,
    TranscriptStatus,
    WhisperModelSpec,
    WhisperRuntimeSpec,
)
from jarvis_lite.voice.recognition.process_manager import (
    SubprocessExecutionResult,
    WhisperSubprocessRunner,
)
from jarvis_lite.voice.recognition.provider import (
    BaseSpeechRecognitionProvider,
    DisabledSpeechProvider,
    FakeSpeechRecognitionProvider,
    WhisperCppProvider,
)
from jarvis_lite.voice.recognition.provider_policy import (
    REGISTERED_PROVIDER_IDS,
    ProviderDescriptor,
    ProviderReadinessState,
    probe_vosk_dependency,
)
from jarvis_lite.voice.recognition.provider_registry import SpeechProviderRegistry
from jarvis_lite.voice.recognition.provider_selection import (
    ProviderSelectionController,
    ProviderSelectionResult,
)
from jarvis_lite.voice.recognition.recognition_service import SpeechRecognitionService
from jarvis_lite.voice.recognition.resource_policy import (
    SttResourceReservation,
    acquire_stt_worker_resources,
)
from jarvis_lite.voice.recognition.temporary_workspace import (
    PrivateTempSttWorkspace,
    create_temp_stt_workspace,
)
from jarvis_lite.voice.recognition.transcript_parser import (
    ParsedWhisperJson,
    parse_whisper_json_output,
)
from jarvis_lite.voice.recognition.transcript_quality import (
    TranscriptQualityEvaluation,
    evaluate_transcript_quality,
)
from jarvis_lite.voice.recognition.vosk_asset_manager import (
    VoskModelSpec,
    VoskPrepPlan,
    VoskVerificationReport,
    import_offline_vosk_model,
    load_vosk_manifest,
    plan_vosk_model_preparation,
    verify_vosk_assets,
)
from jarvis_lite.voice.recognition.vosk_provider import VoskSpeechProvider
from jarvis_lite.voice.recognition.whisper_cli import (
    WhisperCliInvocation,
    build_whisper_cli_invocation,
)

__all__ = [
    "ALLOWED_STT_LANGUAGES",
    "BaseSpeechRecognitionProvider",
    "DisabledSpeechProvider",
    "FakeSpeechRecognitionProvider",
    "FallbackDecision",
    "LANGUAGE_LABELS",
    "ParsedWhisperJson",
    "PreparedAudioInput",
    "PrivateTempSttWorkspace",
    "ProviderDescriptor",
    "ProviderReadinessState",
    "ProviderSelectionController",
    "ProviderSelectionResult",
    "REGISTERED_PROVIDER_IDS",
    "RecognitionMetrics",
    "RecognitionRequest",
    "STT_ERROR_CODES",
    "SpeechModelManifest",
    "SpeechProviderRegistry",
    "SpeechRecognitionService",
    "SttAssetPrepPlan",
    "SttAssetVerificationReport",
    "SttError",
    "SttLifecycleState",
    "SttLocalReceipt",
    "SttResourceReservation",
    "SubprocessExecutionResult",
    "TranscriptQualityEvaluation",
    "TranscriptResult",
    "TranscriptSegment",
    "TranscriptStatus",
    "VoskModelSpec",
    "VoskPrepPlan",
    "VoskSpeechProvider",
    "VoskVerificationReport",
    "WhisperCliInvocation",
    "WhisperCppProvider",
    "WhisperModelSpec",
    "WhisperRuntimeSpec",
    "WhisperSubprocessRunner",
    "acquire_stt_worker_resources",
    "build_whisper_cli_invocation",
    "collect_stt_diagnostics",
    "collect_stt_providers_diagnostics",
    "create_temp_stt_workspace",
    "detect_critical_provider_conflict",
    "download_and_install_stt_assets",
    "evaluate_provider_fallback",
    "evaluate_transcript_quality",
    "import_offline_stt_assets",
    "import_offline_vosk_model",
    "load_speech_manifest",
    "load_stt_local_receipt",
    "load_vosk_manifest",
    "parse_whisper_json_output",
    "plan_stt_asset_preparation",
    "plan_vosk_model_preparation",
    "probe_vosk_dependency",
    "save_stt_local_receipt",
    "validate_and_prepare_audio",
    "validate_ggml_model_header",
    "validate_requested_language",
    "verify_stt_assets",
    "verify_vosk_assets",
]
