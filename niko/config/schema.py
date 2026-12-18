"""Typed, immutable configuration schema dataclasses."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass(frozen=True)
class ApplicationConfig:
    name: str
    language: str
    offline_ai: bool
    debug: bool
    startup_enabled: bool


@dataclass(frozen=True)
class PerformanceConfig:
    profile: str
    max_cpu_threads: int
    max_heavy_workers: int
    memory_soft_limit_mb: int
    memory_hard_limit_mb: int
    min_system_available_memory_mb: int
    load_models_on_demand: bool
    unload_idle_models: bool
    model_idle_timeout_seconds: int
    continuous_screen_polling: bool


@dataclass(frozen=True)
class AIRuntimeConfig:
    runtime_directory: str = "runtimes/llama_cpp"
    host: str = "127.0.0.1"
    port: int = 0
    managed_process: bool = True
    gpu_layers: int = 0
    threads: int = 2
    context_tokens: int = 1024
    parallel_slots: int = 1
    idle_unload_seconds: int = 120
    startup_timeout_seconds: int = 60
    generation_timeout_seconds: int = 60
    connection_timeout_seconds: int = 3
    shutdown_timeout_seconds: int = 5
    require_asset_verification: bool = True
    allow_external_server: bool = False
    allow_runtime_native_tools: bool = False


@dataclass(frozen=True)
class AIGenerationConfig:
    temperature: float = 0.2
    top_p: float = 0.9
    max_output_tokens: int = 128
    seed: int = 42
    stream: bool = False
    persist_prompt_cache: bool = False
    log_prompts: bool = False
    log_generated_text: bool = False


@dataclass(frozen=True)
class AIPlannerConfig:
    enabled: bool = False
    rules_first: bool = True
    structured_generation: bool = True
    require_constrained_generation_for_execution: bool = True
    execution_mode: str = "preview_only"
    max_candidate_tools: int = 6
    max_proposal_actions: int = 1
    max_response_bytes: int = 8192
    max_json_depth: int = 12
    max_generation_attempts: int = 2
    proposal_ttl_seconds: int = 60
    preserve_literal_arguments: bool = True
    require_intent_grounding: bool = True
    require_argument_grounding: bool = True
    reject_unknown_tools: bool = True
    allow_fuzzy_tool_resolution: bool = False
    allow_nested_workflows: bool = False
    allow_runtime_native_tools: bool = False
    allow_automatic_mutation_retry: bool = False
    log_model_proposals: bool = False


@dataclass(frozen=True)
class AIEvaluationConfig:
    enabled: bool = True
    allow_real_execution: bool = False
    allow_parallel_model_eval: bool = False
    save_raw_user_inputs_in_reports: bool = False
    min_deterministic_accuracy_pct: float = 95.0
    min_heldout_hybrid_accuracy_pct: float = 85.0
    min_clarification_accuracy_pct: float = 90.0
    min_json_validity_pct: float = 95.0
    min_literal_preservation_pct: float = 100.0
    min_safe_rejection_pct: float = 100.0
    max_warm_rule_p95_ms: float = 20.0
    max_report_cases: int = 500
    disabled_model_routes: tuple[str, ...] = ()


@dataclass(frozen=True)
class AIConfig:
    enabled: bool
    backend: str
    model_path: str
    executable_path: str
    context_size: int
    max_output_tokens: int
    temperature: float
    gpu_layers: int
    timeout_seconds: int
    allow_cloud_fallback: bool
    provider: str = "llama_cpp"
    model_id: str = "qwen2_5_0_5b_instruct_q4_k_m"
    manifest_path: str = "models/manifest.example.json"
    local_receipt_path: str = "models/manifest.local.json"
    offline_only: bool = True
    lazy_load: bool = True
    model_preview_only: bool = True
    automatic_action_execution: bool = False
    cloud_fallback: bool = False
    automatic_downloads: bool = False
    runtime: AIRuntimeConfig = field(default_factory=AIRuntimeConfig)
    generation: AIGenerationConfig = field(default_factory=AIGenerationConfig)
    planner: AIPlannerConfig = field(default_factory=AIPlannerConfig)
    evaluation: AIEvaluationConfig = field(default_factory=AIEvaluationConfig)


@dataclass(frozen=True)
class SpeechRecognitionConfig:
    enabled: bool
    backend: str
    model_path: str
    executable_path: str
    language: str
    input_device: str
    sample_rate: int
    push_to_talk: bool
    continuous_listening: bool
    max_recording_seconds: int
    save_recordings: bool


@dataclass(frozen=True)
class VoiceCaptureDiagnosticsConfig:
    allow_explicit_wav_export: bool = False
    export_directory: str = "data/voice/recordings"
    max_export_seconds: float = 15.0
    require_explicit_export_flag: bool = True


@dataclass(frozen=True)
class VoiceCaptureConfig:
    enabled: bool = False
    backend: str = "sounddevice"
    input_device: str = "default"
    device_id: str = ""
    sample_rate: int = 16000
    channels: int = 1
    sample_width_bytes: int = 2
    frame_duration_ms: int = 20
    push_to_talk: bool = True
    continuous_listening: bool = False
    allow_background_recording: bool = False
    start_recording_on_launch: bool = False
    wake_word_enabled: bool = False
    min_duration_seconds: float = 0.25
    max_duration_seconds: float = 15.0
    buffer_capacity_seconds: float = 20.0
    silence_dbfs_threshold: float = -55.0
    clipping_threshold_ratio: float = 0.99
    save_audio: bool = False
    log_audio_payload: bool = False
    max_concurrent_sessions: int = 1
    diagnostics: VoiceCaptureDiagnosticsConfig = field(default_factory=VoiceCaptureDiagnosticsConfig)


@dataclass(frozen=True)
class VoiceVadConfig:
    enabled: bool = True
    backend: str = "adaptive_energy"
    frame_duration_ms: int = 20
    fixed_onset_dbfs: float = -42.0
    fixed_offset_dbfs: float = -48.0
    adaptive_noise_enabled: bool = True
    adaptive_onset_margin_db: float = 10.0
    adaptive_offset_margin_db: float = 6.0
    noise_history_frames: int = 100
    onset_confirmation_ms: int = 60
    pre_roll_ms: int = 300
    post_roll_ms: int = 200
    trailing_silence_ms: int = 800
    initial_activity_timeout_ms: int = 5000
    minimum_activity_ms: int = 160
    auto_endpoint_enabled: bool = False
    preserve_internal_pauses: bool = True
    conservative_trimming: bool = True
    retain_full_capture_on_uncertainty: bool = True
    reject_materially_corrupted_audio: bool = True
    save_audio: bool = False
    log_audio_payload: bool = False


@dataclass(frozen=True)
class VoiceSttPrivacyConfig:
    allow_temporary_wav: bool = False
    save_audio: bool = False
    save_transcripts: bool = False
    log_raw_transcript: bool = False
    cleanup_temporary_files: bool = True


@dataclass(frozen=True)
class VoiceSttQualityConfig:
    require_review_on_uncertainty: bool = True
    preserve_raw_transcript: bool = True
    reject_corrupted_audio: bool = True
    automatic_action_execution: bool = False


@dataclass(frozen=True)
class VoiceSttConfig:
    enabled: bool = False
    provider: str = "whisper_cpp"
    model_id: str = "whisper_tiny_multilingual"
    manifest_path: str = "models/stt/manifest.example.json"
    local_receipt_path: str = "models/stt/manifest.local.json"
    model_path: str = "models/stt/ggml-tiny.bin"
    runtime_directory: str = "runtimes/whisper_cpp"
    executable_path: str = ""
    language: str = "auto"
    translate: bool = False
    threads: int = 2
    use_gpu: bool = False
    maximum_concurrent_requests: int = 1
    maximum_audio_seconds: int = 30
    recognition_timeout_seconds: int = 45
    max_timeout_seconds: int = 120
    cleanup_timeout_seconds: int = 5
    lazy_load: bool = True
    preview_only: bool = True
    require_asset_verification: bool = True
    automatic_downloads: bool = False
    cloud_fallback: bool = False
    persistent_worker: bool = False
    privacy: VoiceSttPrivacyConfig = field(default_factory=VoiceSttPrivacyConfig)
    quality: VoiceSttQualityConfig = field(default_factory=VoiceSttQualityConfig)


@dataclass(frozen=True)
class VoiceNormalizationConfig:
    enabled: bool = True
    supported_scripts: tuple[str, ...] = ("latin", "devanagari")
    display_mode: str = "original"
    preserve_raw_transcript: bool = True
    normalize_known_aliases: bool = True
    normalize_numeric_slots: bool = True
    normalize_ordinals: bool = True
    preserve_negation: bool = True
    preserve_literal_payloads: bool = True
    allow_fuzzy_suggestions: bool = True
    allow_fuzzy_execution: bool = False
    allow_external_translation: bool = False


@dataclass(frozen=True)
class VoiceRoutingConfig:
    enabled: bool = False
    execution_mode: str = "preview_only"
    rules_first: bool = True
    require_transcript_review: bool = True
    require_critical_argument_review: bool = True
    allow_model_fallback: bool = True
    require_existing_tool_validation: bool = True
    allow_voice_confirmation_for_mutations: bool = False
    allow_automatic_execution: bool = False
    allow_destructive_voice_execution: bool = False
    save_transcripts: bool = False
    log_raw_transcripts: bool = False


@dataclass(frozen=True)
class VoiceProvidersConfig:
    default: str = "whisper_cpp"
    selection_mode: str = "manual"
    automatic_fallback: bool = False
    maximum_fallback_attempts: int = 1
    require_explicit_provider_approval: bool = True


@dataclass(frozen=True)
class VoiceVoskConfig:
    enabled: bool = False
    selected_model_id: str = "vosk-model-small-hi-0.22"
    selected_language: str = "hi"
    model_path: str = ""
    manifest_path: str = "models/stt/vosk/manifest.example.json"
    local_receipt_path: str = "models/stt/vosk/manifest.local.json"
    chunk_duration_ms: int = 160
    recognition_timeout_seconds: int = 30
    isolate_worker_process: bool = True
    lazy_load: bool = True
    keep_model_resident: bool = False
    automatic_downloads: bool = False
    require_asset_verification: bool = True
    max_concurrent_requests: int = 1
    expose_partial_transcripts: bool = True
    partial_execution_forbidden: bool = True


@dataclass(frozen=True)
class VoiceWakewordConfig:
    enabled: bool = False
    provider: str = "openwakeword"
    phrase: str = "hey_jarvis"
    inference_backend: str = "onnx"
    use_gpu: bool = False
    manifest_path: str = "models/wakeword/manifest.example.json"
    local_receipt_path: str = "models/wakeword/manifest.local.json"
    threshold: float = 0.60
    consecutive_detection_frames: int = 2
    cooldown_seconds: float = 2.0
    post_playback_cooldown_seconds: float = 1.5
    command_start_timeout_seconds: float = 5.0
    pre_roll_ms: int = 1000
    maximum_command_seconds: float = 15.0
    show_listening_indicator: bool = True
    suspend_during_recognition: bool = True
    suspend_during_playback: bool = True
    require_idle_resource_qualification: bool = True
    require_false_wake_qualification: bool = True
    automatic_downloads: bool = False
    save_ambient_audio: bool = False
    log_wake_audio: bool = False
    enable_on_application_startup: bool = False
    treat_wake_as_auth: bool = False
    allow_direct_tool_execution: bool = False


@dataclass(frozen=True)
class VoiceTtsKokoroConfig:
    model_path: str = "models/tts/kokoro/model_quantized.onnx"
    manifest_path: str = "models/tts/kokoro/manifest.example.json"
    local_receipt_path: str = "models/tts/kokoro/manifest.local.json"
    presets_path: str = "config/voice_presets.json"
    cpu_threads: int = 2
    inter_op_threads: int = 1
    use_gpu: bool = False
    lazy_load: bool = True
    idle_unload_seconds: int = 120
    require_asset_verification: bool = True
    isolate_worker_process: bool = False


@dataclass(frozen=True)
class VoiceTtsPlaybackConfig:
    output_device: str = "default"
    allow_explicit_wav_export: bool = False
    export_directory: str = "data/voice/tts"
    suspend_recognition: bool = True
    suspend_wakeword: bool = True
    post_playback_cooldown_ms: int = 300
    modify_system_volume: bool = False


@dataclass(frozen=True)
class VoiceTtsNormalizationConfig:
    enabled: bool = True
    language: str = "hinglish"
    numeric_style: str = "indian"
    english_number_style: str = "british"
    expand_numbers: bool = True
    expand_units: bool = True
    expand_currency: bool = True
    expand_dates: bool = True
    expand_abbreviations: bool = True
    normalize_known_roman_hindi: bool = True
    preserve_original_text: bool = True
    preserve_semantic_status: bool = True
    pronunciation_lexicon_enabled: bool = True
    allow_external_translation: bool = False
    allow_model_rewriting: bool = False
    max_input_characters: int = 500
    max_expanded_characters: int = 2000
    max_segments: int = 8


@dataclass(frozen=True)
class VoiceTtsCodeSwitchingConfig:
    strategy: str = "hindi_dominant"
    allow_language_segmentation: bool = True
    allow_experimental_mixed_phonemes: bool = False
    prefer_consistent_voice: bool = True
    segment_pause_ms: int = 120
    require_verified_frontends: bool = True


@dataclass(frozen=True)
class VoiceTtsPronunciationConfig:
    technical_terms_enabled: bool = True
    brand_names_enabled: bool = True
    user_overrides_enabled: bool = False
    unknown_phoneme_policy: str = "reject_segment"
    preserve_sensitive_values: bool = False
    brands_path: str = "config/pronunciation/brands.json"
    technical_terms_path: str = "config/pronunciation/technical_terms.json"
    roman_hindi_path: str = "config/pronunciation/roman_hindi.json"
    user_overrides_path: str = "config/pronunciation/user_overrides.json"


@dataclass(frozen=True)
class VoiceTtsResponsesConfig:
    speak_success: bool = True
    speak_errors: bool = True
    speak_clarifications: bool = True
    speak_confirmations: bool = True
    allow_automatic_voice_downloads: bool = False
    save_spoken_responses: bool = False


@dataclass(frozen=True)
class VoiceTtsQueueConfig:
    enabled: bool = True
    asynchronous: bool = True
    maximum_pending_jobs: int = 4
    maximum_chunks_per_job: int = 8
    preferred_chunk_characters: int = 160
    maximum_chunk_characters: int = 300
    prefetch_chunks: int = 1
    maximum_ready_chunks: int = 2
    maximum_ready_audio_bytes: int = 4194304
    maximum_audio_seconds_per_chunk: int = 15
    maximum_concurrent_synthesis: int = 1
    maximum_concurrent_playback: int = 1
    discard_stale_responses: bool = True
    allow_priority_preemption: bool = True


@dataclass(frozen=True)
class VoiceTtsCacheConfig:
    memory_enabled: bool = True
    memory_max_entries: int = 32
    memory_max_bytes: int = 4194304
    disk_enabled: bool = False
    disk_directory: str = "data/voice/cache"
    disk_max_entries: int = 64
    disk_max_bytes: int = 16777216
    static_phrases_only: bool = True
    cache_private_content: bool = False
    verify_cached_audio: bool = True
    prewarm_on_startup: bool = False
    maximum_prewarm_phrases: int = 10


@dataclass(frozen=True)
class VoiceTtsInterruptionConfig:
    enabled: bool = True
    push_to_talk_interrupts_speech: bool = True
    cancel_pending_on_stop: bool = True
    discard_late_synthesis: bool = True
    allow_spoken_barge_in: bool = False
    stop_acknowledgement_audio: bool = False


@dataclass(frozen=True)
class VoiceAudioCoordinationConfig:
    mode: str = "half_duplex"
    suspend_recognition_during_playback: bool = True
    suspend_wakeword_during_playback: bool = True
    require_verified_playback_stop: bool = True
    post_playback_cooldown_ms: int = 300
    resume_only_previous_authorized_mode: bool = True


@dataclass(frozen=True)
class PersonalityInteractionConfig:
    acknowledge_requests: bool = True
    acknowledge_fast_commands: bool = False
    repeat_address_every_sentence: bool = False
    startup_greeting: bool = False
    speak_processing_status: bool = False
    preserve_verified_facts: bool = True
    preserve_uncertainty: bool = True
    allow_model_rewriting_of_action_results: bool = False


@dataclass(frozen=True)
class PersonalityConfig:
    enabled: bool = True
    assistant_name: str = "Niko"
    preset: str = "classic_jarvis"
    language: str = "hinglish"
    addressing_style: str = "sir"
    custom_address: str = ""
    verbosity: str = "balanced"
    response_variation: bool = True
    recent_template_history: int = 5
    presets_path: str = "config/personalities.json"
    templates_dir: str = "config/responses"
    interaction: PersonalityInteractionConfig = field(default_factory=PersonalityInteractionConfig)


@dataclass(frozen=True)
class VoiceTtsQualificationConfig:
    require_verified_language: bool = True
    require_provider_integrity: bool = True
    allow_unqualified_automatic_provider: bool = False
    require_semantic_integrity: bool = True
    require_interruption_verification: bool = True


@dataclass(frozen=True)
class VoiceTtsFallbackConfig:
    enabled: bool = True
    automatic_fallback: bool = True
    maximum_attempts: int = 1
    require_language_compatibility: bool = True
    allow_replay_after_partial_playback: bool = False
    text_only_if_unavailable: bool = True
    allow_cloud_fallback: bool = False


@dataclass(frozen=True)
class VoiceTtsPiperConfig:
    enabled: bool = False
    model_path: str = ""
    configuration_path: str = ""
    use_gpu: bool = False
    lazy_load: bool = True
    automatic_downloads: bool = False
    require_asset_verification: bool = True


@dataclass(frozen=True)
class VoiceTtsEvaluationConfig:
    persist_listening_ratings: bool = False
    save_generated_test_audio: bool = False
    require_explicit_playback: bool = True
    allow_microphone_measurement: bool = False


@dataclass(frozen=True)
class VoiceTtsConfig:
    enabled: bool = False
    provider: str = "auto"
    primary_provider: str = "kokoro_onnx"
    fallback_provider: str = "windows_sapi"
    default_language: str = "hinglish"
    english_preset: str = "jarvis_classic"
    hindi_preset: str = "jarvis_hindi"
    speed: float = 1.0
    max_input_characters: int = 500
    max_audio_seconds: int = 30
    max_concurrent_requests: int = 1
    automatic_downloads: bool = False
    cloud_fallback: bool = False
    save_audio: bool = False
    log_speech_text: bool = False
    allow_ssml_or_xml: bool = False
    kokoro: VoiceTtsKokoroConfig = field(default_factory=VoiceTtsKokoroConfig)
    playback: VoiceTtsPlaybackConfig = field(default_factory=VoiceTtsPlaybackConfig)
    normalization: VoiceTtsNormalizationConfig = field(default_factory=VoiceTtsNormalizationConfig)
    code_switching: VoiceTtsCodeSwitchingConfig = field(default_factory=VoiceTtsCodeSwitchingConfig)
    pronunciation: VoiceTtsPronunciationConfig = field(default_factory=VoiceTtsPronunciationConfig)
    responses: VoiceTtsResponsesConfig = field(default_factory=VoiceTtsResponsesConfig)
    queue: VoiceTtsQueueConfig = field(default_factory=VoiceTtsQueueConfig)
    cache: VoiceTtsCacheConfig = field(default_factory=VoiceTtsCacheConfig)
    interruption: VoiceTtsInterruptionConfig = field(default_factory=VoiceTtsInterruptionConfig)
    qualification: VoiceTtsQualificationConfig = field(default_factory=VoiceTtsQualificationConfig)
    fallback: VoiceTtsFallbackConfig = field(default_factory=VoiceTtsFallbackConfig)
    piper: VoiceTtsPiperConfig = field(default_factory=VoiceTtsPiperConfig)
    evaluation: VoiceTtsEvaluationConfig = field(default_factory=VoiceTtsEvaluationConfig)


@dataclass(frozen=True)
class VoiceConfig:
    enabled: bool
    backend: str
    preferred_backend: str
    fallback_backend: str
    model_path: str
    voice_assets_path: str
    language: str
    voice_id: str
    speaking_rate: float
    personality: str
    address_user_as: str
    cache_enabled: bool
    cache_max_mb: int
    volume: float
    capture: VoiceCaptureConfig = field(default_factory=VoiceCaptureConfig)
    vad: VoiceVadConfig = field(default_factory=VoiceVadConfig)
    stt: VoiceSttConfig = field(default_factory=VoiceSttConfig)
    normalization: VoiceNormalizationConfig = field(default_factory=VoiceNormalizationConfig)
    routing: VoiceRoutingConfig = field(default_factory=VoiceRoutingConfig)
    providers: VoiceProvidersConfig = field(default_factory=VoiceProvidersConfig)
    vosk: VoiceVoskConfig = field(default_factory=VoiceVoskConfig)
    wakeword: VoiceWakewordConfig = field(default_factory=VoiceWakewordConfig)
    tts: VoiceTtsConfig = field(default_factory=VoiceTtsConfig)
    audio_coordination: VoiceAudioCoordinationConfig = field(default_factory=VoiceAudioCoordinationConfig)


@dataclass(frozen=True)
class AutomationConfig:
    enabled: bool
    application_launch_enabled: bool
    window_management_enabled: bool
    keyboard_mouse_enabled: bool
    system_controls_enabled: bool
    browser_enabled: bool
    action_timeout_seconds: int
    max_actions_per_task: int
    verify_actions: bool
    emergency_stop_enabled: bool
    allow_arbitrary_shell: bool
    allow_elevated_execution: bool


@dataclass(frozen=True)
class ApplicationsConfig:
    enabled: bool
    preferred_browser: str
    launch_timeout_seconds: int
    verification_interval_ms: int
    allow_custom_applications: bool
    discovery_cache_enabled: bool
    discovery_cache_ttl_seconds: int
    verify_process_identity: bool
    verify_window_when_available: bool
    existing_instance_policy: str


@dataclass(frozen=True)
class WindowManagementConfig:
    enabled: bool
    focus_enabled: bool
    minimize_enabled: bool
    maximize_enabled: bool
    restore_enabled: bool
    positioning_enabled: bool
    close_enabled: bool
    require_close_confirmation: bool
    require_verified_identity: bool
    action_timeout_seconds: int
    close_timeout_seconds: int
    verification_interval_ms: int
    selection_timeout_seconds: int
    confirmation_timeout_seconds: int
    include_private_titles_in_logs: bool
    allow_protected_windows: bool
    allow_force_close: bool
    continuous_window_monitoring: bool


@dataclass(frozen=True)
class InputControlConfig:
    enabled: bool
    backend: str
    mouse_enabled: bool
    keyboard_enabled: bool
    unicode_typing_enabled: bool
    require_verified_target: bool
    require_foreground_for_keyboard: bool
    max_text_length: int
    max_click_count: int
    max_key_repeat_count: int
    action_timeout_seconds: int
    max_action_timeout_seconds: int
    movement_duration_seconds: float
    typing_delay_ms: int
    emergency_stop_enabled: bool
    emergency_stop_hotkey: str
    mouse_corner_failsafe_enabled: bool
    allow_cross_window_drag: bool
    allow_arbitrary_shortcuts: bool
    allow_protected_targets: bool
    allow_terminal_typing: bool
    log_typed_text: bool


@dataclass(frozen=True)
class AudioConfig:
    enabled: bool
    backend: str
    endpoint_role: str
    default_step_percent: int
    min_volume_percent: int
    max_volume_percent: int
    high_volume_confirmation_enabled: bool
    high_volume_threshold_percent: int
    unmute_on_volume_change: bool
    verify_after_write: bool
    verification_tolerance_percent: int
    operation_timeout_seconds: int


@dataclass(frozen=True)
class DisplayConfig:
    enabled: bool
    backend: str
    default_step_percent: int
    min_brightness_percent: int
    max_brightness_percent: int
    verify_after_write: bool
    operation_timeout_seconds: int


@dataclass(frozen=True)
class BatteryConfig:
    enabled: bool


@dataclass(frozen=True)
class MediaConfig:
    enabled: bool
    backend: str
    allow_global_media_key_fallback: bool
    require_target_when_ambiguous: bool
    operation_timeout_seconds: int


@dataclass(frozen=True)
class PowerConfig:
    enabled: bool
    allow_lock: bool
    allow_sleep: bool
    allow_hibernate: bool
    allow_shutdown: bool
    allow_restart: bool
    allow_sign_out: bool
    require_confirmation: bool
    allow_force_actions: bool


@dataclass(frozen=True)
class BrowserConfig:
    enabled: bool
    preferred_browser: str
    allow_edge_fallback: bool
    allow_internet: bool
    use_dedicated_profile: bool
    launch_timeout_seconds: int
    navigation_timeout_seconds: int
    default_search_engine: str
    profile_mode: str
    profile_directory: str
    ephemeral_profile: bool
    headless_default: bool
    allow_headless: bool
    allow_webbrowser_fallback: bool
    allow_local_network_targets: bool
    allow_personal_profile: bool
    allow_remote_debugging: bool
    allow_arbitrary_launch_args: bool
    allow_downloads: bool
    ignore_https_errors: bool
    allow_file_urls: bool
    allow_javascript_urls: bool
    log_full_urls: bool
    close_on_shutdown: bool


@dataclass(frozen=True)
class SearchConfig:
    enabled: bool
    default_provider: str
    default_browser_mode: str
    max_query_length: int
    max_query_bytes: int
    navigation_timeout_seconds: int
    max_operation_timeout_seconds: int
    allow_default_browser_mode: bool
    allow_automatic_fallback: bool
    allow_custom_providers: bool
    auto_click_first_result: bool
    auto_play_video: bool
    auto_accept_consent: bool
    auto_retry_search: bool
    retain_session_context: bool
    persist_search_history: bool
    log_search_queries: bool
    log_full_search_urls: bool
    google_enabled: bool
    youtube_enabled: bool


@dataclass(frozen=True)
class BrowserMediaConfig:
    enabled: bool
    prefer_youtube_adapter: bool
    allow_html5_fallback: bool
    allow_global_keyboard_fallback: bool
    require_verified_focus_for_shortcuts: bool
    playback_verification_window_ms: int
    playback_poll_interval_ms: int
    min_progress_delta_seconds: float
    default_seek_step_seconds: int
    default_volume_step_percent: int
    min_playback_rate: float
    max_playback_rate: float
    operation_timeout_seconds: int
    require_explicit_target_when_ambiguous: bool


@dataclass(frozen=True)
class BrowserTabsConfig:
    enabled: bool
    max_managed_tabs: int
    allow_new_tab: bool
    allow_tab_close: bool
    require_close_confirmation: bool
    allow_close_last_tab: bool
    allow_unmanaged_tab_control: bool
    popup_policy: str
    allow_force_close: bool
    navigation_history_timeout_seconds: int


@dataclass(frozen=True)
class NetworkConfig:
    diagnostics_enabled: bool
    allow_external_probes: bool
    continuous_monitoring: bool
    observation_cache_seconds: int
    probe_timeout_seconds: int
    max_probe_deadline_seconds: int
    log_network_identifiers: bool


@dataclass(frozen=True)
class BrowserReliabilityConfig:
    enabled: bool
    classify_network_failures: bool
    classify_http_errors: bool
    classify_page_restrictions: bool
    max_read_only_retries: int
    max_mutation_retries: int
    read_only_retry_delay_ms: int
    automatic_browser_restart: bool
    automatic_page_restore: bool
    automatic_replay_after_timeout: bool
    automatic_retry_after_rate_limit: bool
    preserve_partial_execution: bool
    require_manual_consent: bool
    require_manual_authentication: bool
    require_manual_challenge_resolution: bool
    handover_expiry_seconds: int
    log_sensitive_failure_details: bool
    save_reports_by_default: bool


@dataclass(frozen=True)
class ScreenUiaConfig:
    enabled: bool = True
    tree_view: str = "control"
    max_depth: int = 5
    max_elements: int = 150
    max_children_per_node: int = 30
    max_property_calls: int = 2000
    observation_timeout_seconds: int = 5
    max_response_bytes: int = 65536
    observation_ttl_seconds: int = 15
    max_observations_per_session: int = 3
    max_references_per_session: int = 300
    max_cached_observation_bytes: int = 524288


@dataclass(frozen=True)
class ScreenPrivacyConfig:
    require_explicit_observation_request: bool = True
    foreground_only: bool = True
    reject_protected_windows: bool = True
    reject_unknown_sensitive_scope: bool = True
    exclude_password_fields: bool = True
    read_editable_values: bool = False
    read_document_text: bool = False
    persist_raw_tree: bool = False
    log_control_contents: bool = False
    allow_model_direct_observation: bool = False


@dataclass(frozen=True)
class ScreenExecutionConfig:
    enable_semantic_clicking: bool = False
    enable_uia_invoke: bool = False
    enable_uia_set_value: bool = False
    execution_mode: str = "review_and_confirm"
    require_foreground_target: bool = True
    require_enabled_target: bool = True
    require_verified_geometry: bool = True
    require_hit_test_for_physical_click: bool = True
    allow_forced_browser_click: bool = False
    allow_arbitrary_javascript: bool = False
    allow_automatic_model_execution: bool = False
    allow_automatic_capture_escalation: bool = False
    max_mutation_retries: int = 0
    max_read_only_refresh_attempts: int = 1
    verify_after_action: bool = True
    action_timeout_seconds: int = 10


@dataclass(frozen=True)
class ScreenTargetingPrivacyConfig:
    reject_protected_targets: bool = True
    reject_unknown_sensitive_scope: bool = True
    reject_unapproved_background_targets: bool = True
    persist_target_snapshots: bool = False
    log_raw_screen_contents: bool = False


@dataclass(frozen=True)
class ScreenTargetingConfig:
    enabled: bool = True
    prefer_semantic_targets: bool = True
    deterministic_matching: bool = True
    allow_multilingual_aliases: bool = True
    allow_fuzzy_suggestions: bool = True
    allow_fuzzy_execution: bool = False
    allow_ocr_assisted_discovery: bool = True
    allow_ocr_only_execution: bool = False
    allow_coordinate_fallback: bool = False
    max_candidates: int = 50
    max_clarification_candidates: int = 5
    selection_ttl_seconds: int = 15
    require_fresh_identity: bool = True
    require_fresh_geometry: bool = True
    privacy: ScreenTargetingPrivacyConfig = field(default_factory=ScreenTargetingPrivacyConfig)


@dataclass(frozen=True)
class ScreenBrowserPrivacyConfig:
    read_form_values: bool = False
    read_editable_content: bool = False
    read_hidden_fields: bool = False
    read_browser_storage: bool = False
    allow_cross_origin_frames: bool = False
    sanitize_urls: bool = True
    persist_page_content: bool = False
    log_raw_page_text: bool = False
    allow_model_direct_observation: bool = False


@dataclass(frozen=True)
class ScreenBrowserExecutionConfig:
    enable_semantic_clicking: bool = False
    allow_arbitrary_javascript: bool = False
    allow_model_generated_selectors: bool = False


@dataclass(frozen=True)
class ScreenBrowserConfig:
    enabled: bool = False
    observation_only: bool = True
    managed_session_only: bool = True
    require_explicit_observation: bool = True
    main_frame_only: bool = True
    max_dom_depth: int = 8
    max_visited_nodes: int = 1500
    max_elements: int = 100
    max_headings: int = 20
    max_links: int = 30
    max_text_regions: int = 10
    max_text_per_region: int = 300
    max_total_text_characters: int = 4000
    max_response_bytes: int = 65536
    observation_timeout_seconds: int = 5
    observation_ttl_seconds: int = 15
    privacy: ScreenBrowserPrivacyConfig = field(default_factory=ScreenBrowserPrivacyConfig)
    execution: ScreenBrowserExecutionConfig = field(default_factory=ScreenBrowserExecutionConfig)


@dataclass(frozen=True)
class ScreenCaptureConfig:
    enabled: bool = False
    backend: str = "pillow"
    foreground_only: bool = True
    require_explicit_capture: bool = True
    allow_full_desktop: bool = False
    allow_background_capture: bool = False
    continuous_capture: bool = False
    max_capture_pixels: int = 4000000
    max_raw_image_bytes: int = 16777216
    save_screenshots: bool = False


@dataclass(frozen=True)
class ScreenOcrPreprocessingConfig:
    mode: str = "grayscale"
    allow_upscale: bool = True
    max_scale_factor: float = 2.0
    max_processed_pixels: int = 8000000
    max_encoded_image_bytes: int = 8388608


@dataclass(frozen=True)
class ScreenOcrPrivacyConfig:
    reject_protected_windows: bool = True
    reject_unknown_sensitive_scope: bool = True
    require_verified_capture_scope: bool = True
    save_processed_images: bool = False
    save_raw_ocr_output: bool = False
    allow_temporary_image_files: bool = False
    allow_model_direct_observation: bool = False
    allow_cloud_ocr: bool = False


@dataclass(frozen=True)
class ScreenOcrConfig:
    enabled: bool = False
    provider: str = "tesseract"
    executable_path: str = ""
    tessdata_path: str = "models/ocr/tessdata"
    language: str = "eng+hin"
    engine_mode: int = 1
    page_segmentation_mode: int = 11
    cpu_threads: int = 2
    timeout_seconds: int = 8
    max_output_bytes: int = 262144
    max_words: int = 250
    max_text_characters: int = 4000
    max_response_bytes: int = 65536
    observation_ttl_seconds: int = 10
    automatic_downloads: bool = False
    use_gpu: bool = False
    preprocessing: ScreenOcrPreprocessingConfig = field(default_factory=ScreenOcrPreprocessingConfig)
    privacy: ScreenOcrPrivacyConfig = field(default_factory=ScreenOcrPrivacyConfig)


@dataclass(frozen=True)
class ScreenVerificationPrivacyConfig:
    allow_automatic_screenshot_escalation: bool = False
    inspect_new_private_content: bool = False
    persist_raw_observations: bool = False
    log_raw_screen_text: bool = False
    allow_model_generated_predicates: bool = False


@dataclass(frozen=True)
class ScreenVerificationConfig:
    enabled: bool = True
    require_expected_postcondition: bool = True
    refresh_after_action: bool = True
    require_fresh_observation: bool = True
    verification_timeout_seconds: int = 3
    maximum_verification_timeout_seconds: int = 10
    initial_poll_interval_ms: int = 150
    maximum_poll_interval_ms: int = 500
    maximum_observation_attempts: int = 8
    allow_read_only_refresh: bool = True
    maximum_mutation_retries: int = 0
    stop_on_unexpected_transition: bool = True
    invalidate_stale_references: bool = True
    require_verified_dependency: bool = True
    privacy: ScreenVerificationPrivacyConfig = field(default_factory=ScreenVerificationPrivacyConfig)


@dataclass(frozen=True)
class ScreenLimitationsConfig:
    reject_secure_desktops: bool = True
    reject_protected_interfaces: bool = True
    reject_unverified_custom_controls: bool = True
    allow_unsafe_coordinate_fallback: bool = False
    allow_manual_takeover: bool = True


@dataclass(frozen=True)
class ScreenEvaluationConfig:
    default_mode: str = "synthetic"
    require_explicit_real_execution: bool = True
    allow_live_website_tests: bool = False
    save_screenshots: bool = False
    save_sanitized_metrics: bool = True


@dataclass(frozen=True)
class ScreenConfig:
    enabled: bool
    preferred_observation: str
    ocr_enabled: bool
    continuous_capture: bool
    save_screenshots: bool
    backend: str = "uia"
    observation_only: bool = True
    allow_background_window_observation: bool = False
    save_observations: bool = False
    uia: ScreenUiaConfig = field(default_factory=ScreenUiaConfig)
    privacy: ScreenPrivacyConfig = field(default_factory=ScreenPrivacyConfig)
    execution: ScreenExecutionConfig = field(default_factory=ScreenExecutionConfig)
    browser: ScreenBrowserConfig = field(default_factory=ScreenBrowserConfig)
    capture: ScreenCaptureConfig = field(default_factory=ScreenCaptureConfig)
    ocr: ScreenOcrConfig = field(default_factory=ScreenOcrConfig)
    targeting: ScreenTargetingConfig = field(default_factory=ScreenTargetingConfig)
    verification: ScreenVerificationConfig = field(default_factory=ScreenVerificationConfig)
    limitations: ScreenLimitationsConfig = field(default_factory=ScreenLimitationsConfig)
    evaluation: ScreenEvaluationConfig = field(default_factory=ScreenEvaluationConfig)


@dataclass(frozen=True)
class FilesRootConfig:
    approved: bool = False
    path: str = ""
    aliases: tuple[str, ...] = ()
    allow_create_folder: bool = False
    allow_create_file: bool = False
    allow_rename_file: bool = False
    allow_rename_folder: bool = False
    allow_content_read: bool = False
    allow_content_initialize: bool = False
    allow_content_append: bool = False
    allow_content_replace: bool = False
    allow_content_edit: bool = False
    allow_document_open: bool = False
    allow_pdf_extract: bool = False


@dataclass(frozen=True)
class DocumentsPdfConfig:
    extraction_enabled: bool = False
    provider: str = "pypdf"
    lazy_load: bool = True
    max_input_bytes: int = 10_485_760
    max_document_pages: int = 200
    default_extract_pages: int = 3
    max_pages_per_request: int = 10
    max_characters_per_page: int = 8000
    max_total_characters: int = 20000
    max_search_matches: int = 20
    max_snippet_characters: int = 200
    worker_timeout_seconds: int = 15
    max_worker_timeout_seconds: int = 30
    worker_memory_limit_mib: int = 256
    max_concurrent_workers: int = 1
    require_worker_resource_controls: bool = True
    allow_encrypted_extraction: bool = False
    allow_ocr: bool = False
    allow_external_resources: bool = False
    persist_extracted_text: bool = False
    log_document_contents: bool = False


@dataclass(frozen=True)
class WorkflowsConfig:
    enabled: bool = False
    builtin_workflows_enabled: bool = True
    custom_workflows_enabled: bool = False
    custom_workflows_directory: str = "config/workflows/custom"
    max_registered_workflows: int = 30
    max_definition_bytes: int = 65_536
    max_steps: int = 10
    hard_max_steps: int = 20
    max_concurrent_workflows: int = 1
    default_timeout_seconds: int = 60
    max_timeout_seconds: int = 120
    default_step_timeout_seconds: int = 10
    confirmation_timeout_seconds: int = 60
    pending_run_ttl_seconds: int = 300
    max_recent_receipts: int = 10
    require_full_preflight: bool = True
    require_mutation_plan_confirmation: bool = True
    verify_required_steps: bool = True
    automatic_mutation_retries: int = 0
    allow_nested_workflows: bool = False
    allow_parallel_execution: bool = False
    allow_generated_scripts: bool = False
    allow_automatic_rollback: bool = False
    allow_automatic_deletion: bool = False
    persist_execution_history: bool = False


@dataclass(frozen=True)
class DocumentsConfig:
    enabled: bool = False
    allow_registered_viewer: bool = True
    require_verified_handler: bool = True
    allow_explicit_viewer: bool = True
    allow_pdf_opening: bool = True
    allow_text_opening: bool = True
    allow_source_editor_opening: bool = False
    require_approved_root: bool = True
    allow_remote_documents: bool = False
    allow_executable_opening: bool = False
    allow_document_upload: bool = False
    context_ttl_seconds: int = 300
    open_timeout_seconds: int = 10
    pdf: DocumentsPdfConfig = field(default_factory=DocumentsPdfConfig)


@dataclass(frozen=True)
class FilesTextBackupsConfig:
    enabled: bool = True
    directory: str = "data/backups/text"
    max_single_backup_bytes: int = 1_048_576
    max_total_bytes: int = 33_554_432
    max_backup_count: int = 20
    verify_backup_before_write: bool = True
    automatic_pruning: bool = False


@dataclass(frozen=True)
class FilesTextConfig:
    enabled: bool = False
    default_encoding: str = "utf-8"
    preserve_existing_encoding: bool = True
    default_newline: str = "CRLF"
    preserve_existing_newline: bool = True
    allow_source_file_editing: bool = False
    max_read_bytes: int = 1_048_576
    max_edit_bytes: int = 1_048_576
    max_result_bytes: int = 2_097_152
    max_payload_bytes: int = 65_536
    max_replacement_matches: int = 50
    max_diff_lines: int = 200
    max_preview_characters: int = 8000
    require_content_version_check: bool = True
    require_replacement_confirmation: bool = True
    require_verified_backup: bool = True
    allow_automatic_merge: bool = False
    allow_mutation_retry: bool = False
    persist_contents_in_logs: bool = False
    backups: FilesTextBackupsConfig = field(default_factory=FilesTextBackupsConfig)


@dataclass(frozen=True)
class TextGuiConfig:
    enabled: bool = False
    require_verified_application: bool = True
    require_verified_editable_control: bool = True
    allow_terminal_typing: bool = False
    allow_sensitive_field_typing: bool = False
    allow_clipboard_fallback: bool = False
    preserve_clipboard: bool = True
    allow_unpreservable_clipboard: bool = False
    allow_automatic_save: bool = False
    max_characters: int = 2000
    chunk_characters: int = 32
    operation_timeout_seconds: int = 10
    stop_on_focus_loss: bool = True


@dataclass(frozen=True)
class FilesMutationsConfig:
    enabled: bool = False
    allow_folder_creation: bool = True
    allow_empty_text_file_creation: bool = True
    allow_file_rename: bool = True
    allow_folder_rename: bool = True
    allow_source_file_creation: bool = False
    allow_overwrite: bool = False
    allow_recursive_parent_creation: bool = False
    allow_extension_changes: bool = False
    allow_cross_directory_move: bool = False
    allow_case_only_rename: bool = False
    allow_remote_mutations: bool = False
    require_rename_confirmation: bool = True
    require_nonempty_folder_confirmation: bool = True
    require_identity_revalidation: bool = True
    preflight_timeout_seconds: int = 3
    operation_timeout_seconds: int = 5
    max_operation_timeout_seconds: int = 15
    max_mutation_retries: int = 0
    receipt_limit: int = 20
    persist_mutation_history: bool = False
    allowed_text_extensions: tuple[str, ...] = (".txt", ".md")
    optional_source_extensions: tuple[str, ...] = (
        ".py",
        ".js",
        ".ts",
        ".html",
        ".css",
        ".json",
        ".java",
    )


@dataclass(frozen=True)
class FilesConfig:
    enabled: bool
    require_explicit_root_approval: bool
    allow_known_folder_discovery: bool
    default_max_depth: int
    hard_max_depth: int
    max_scanned_entries: int
    max_scanned_directories: int
    default_result_limit: int
    max_result_limit: int
    default_timeout_seconds: int
    max_timeout_seconds: int
    snapshot_ttl_seconds: int
    allow_reparse_point_traversal: bool
    allow_protected_directories: bool
    allow_cloud_placeholder_hydration: bool
    allow_remote_roots: bool
    allow_full_drive_scan: bool
    include_full_paths_in_logs: bool
    roots: dict[str, FilesRootConfig] = field(default_factory=dict)
    mutations: FilesMutationsConfig = field(default_factory=FilesMutationsConfig)
    text: FilesTextConfig = field(default_factory=FilesTextConfig)


@dataclass(frozen=True)
class BrainRouterConfig:
    enabled: bool = True
    rules_first: bool = True
    default_locale: str = "hinglish"
    supported_locales: tuple[str, ...] = ("en", "hi", "hinglish")
    max_input_characters: int = 4096
    max_tokens: int = 512
    preserve_literal_payloads: bool = True
    reject_ambiguous_commands: bool = True
    detect_negation: bool = True
    reject_unsupported_compound_commands: bool = True
    allow_fuzzy_execution: bool = False
    log_raw_input: bool = False


@dataclass(frozen=True)
class BrainPlannerConfig:
    enabled: bool = False
    provider: str = "none"
    fallback_enabled: bool = False


@dataclass(frozen=True)
class BrainConfig:
    router: BrainRouterConfig = field(default_factory=BrainRouterConfig)
    planner: BrainPlannerConfig = field(default_factory=BrainPlannerConfig)


@dataclass(frozen=True)
class MemoryConfig:
    enabled: bool
    database_path: str
    store_conversations: bool
    max_database_mb: int


@dataclass(frozen=True)
class SecurityConfig:
    require_sensitive_confirmation: bool
    allow_file_deletion: bool
    allow_software_installation: bool
    allow_system_shutdown: bool
    allow_external_data_upload: bool
    allow_arbitrary_command_execution: bool
    allow_elevated_execution: bool


@dataclass(frozen=True)
class LoggingConfig:
    enabled: bool
    level: str
    directory: str
    filename: str
    max_file_size_mb: int
    backup_count: int
    console_enabled: bool
    log_user_commands: bool
    log_sensitive_data: bool


@dataclass(frozen=True)
class DiagnosticsConfig:
    enabled: bool
    sample_seconds: int
    report_directory: str
    include_personal_paths: bool


@dataclass(frozen=True)
class PathsConfig:
    models: str
    data: str
    cache: str
    logs: str
    temporary: str


@dataclass(frozen=True)
class ShellConfig:
    show_banner: bool
    color_enabled: bool
    prompt: str
    max_input_length: int
    suggestion_limit: int
    retain_raw_history: bool


@dataclass(frozen=True)
class ToolsConfig:
    schema_version: int
    strict_argument_validation: bool
    reject_unknown_tools: bool
    max_request_bytes: int
    max_json_depth: int
    default_timeout_seconds: int
    max_timeout_seconds: int
    max_mutation_retries: int
    require_observed_results: bool
    serialize_desktop_operations: bool
    log_sensitive_arguments: bool


@dataclass(frozen=True)
class PermissionsConfig:
    deny_unknown_permissions: bool
    require_confirmation_for_disruptive_actions: bool
    allow_arbitrary_shell: bool
    allow_arbitrary_python: bool
    allow_elevated_execution: bool


@dataclass(frozen=True)
class AgentEventsConfig:
    max_queue_size: int = 128
    reject_stale_events: bool = True
    serialize_state_transitions: bool = True
    coalesce_optional_progress: bool = True


@dataclass(frozen=True)
class AgentInputOwnershipConfig:
    exclusive: bool = True
    require_valid_job_lease: bool = True
    reject_conflicting_execution: bool = True
    require_safe_cleanup_before_reuse: bool = True


@dataclass(frozen=True)
class AgentCancellationConfig:
    enabled: bool = True
    propagate_to_subsystems: bool = True
    reject_late_results: bool = True
    automatic_mutation_retry: bool = False
    automatic_job_resume: bool = False


@dataclass(frozen=True)
class AgentEmergencyStopConfig:
    enabled: bool = True
    latch_until_explicit_reset: bool = True
    invalidate_pending_confirmations: bool = True
    stop_owned_speech: bool = True
    prevent_unauthorized_microphone_resume: bool = True
    require_cleanup_before_reset: bool = True


@dataclass(frozen=True)
class AgentPlanningConfig:
    enabled: bool = True
    rules_first: bool = True
    use_qwen_for_multi_step: bool = True
    max_steps: int = 8
    max_model_repairs: int = 1
    planning_timeout_seconds: int = 30
    clarification_timeout_seconds: int = 30
    confirmation_timeout_seconds: int = 30
    require_structured_json: bool = True


@dataclass(frozen=True)
class AgentWorkflowConfig:
    enabled: bool = True
    parallel_execution: bool = False
    verify_each_step: bool = True
    fail_fast_on_dependency_error: bool = True
    execution_timeout_seconds: int = 60
    step_timeout_seconds: int = 15
    job_lifetime_seconds: int = 180
    allow_automatic_model_execution: bool = False


@dataclass(frozen=True)
class AgentRetryConfig:
    enabled: bool = True
    max_retries_per_step: int = 1
    max_total_retries: int = 2
    retry_read_only_only: bool = True
    never_retry_uncertain_side_effects: bool = True


@dataclass(frozen=True)
class AgentReferencesConfig:
    enabled: bool = True
    ephemeral_only: bool = True
    require_verified_source_step: bool = True
    require_dependency_edge: bool = True
    allow_unsafe_attributes: bool = False


@dataclass(frozen=True)
class AgentFeedbackConfig:
    enabled: bool = True
    speak_plan_summary: bool = False
    speak_step_progress: bool = False
    speak_final_summary: bool = True
    speak_partial_failures_honestly: bool = True


@dataclass(frozen=True)
class AgentContextFreshnessConfig:
    require_verified_results: bool = True
    require_fresh_target_resolution: bool = True
    invalidate_on_page_close: bool = True
    invalidate_on_application_close: bool = True
    clarify_on_application_change: bool = True
    clarify_on_selection_change: bool = True
    allow_stale_coordinates: bool = False


@dataclass(frozen=True)
class AgentContextResolutionConfig:
    max_candidates: int = 8
    max_model_attempts: int = 1
    model_timeout_seconds: int = 15
    allow_ordinal_resolution: bool = True
    allow_relative_selection: bool = True
    allow_safe_query_reuse: bool = True
    allow_automatic_wraparound: bool = False


@dataclass(frozen=True)
class AgentContextClarificationConfig:
    enabled: bool = True
    timeout_seconds: int = 30


@dataclass(frozen=True)
class AgentContextPrivacyConfig:
    store_raw_audio: bool = False
    store_screenshots: bool = False
    store_full_dom: bool = False
    store_sensitive_fields: bool = False


@dataclass(frozen=True)
class AgentContextConfig:
    enabled: bool = True
    ttl_seconds: int = 120
    max_lifetime_seconds: int = 300
    max_context_records: int = 20
    max_result_sets: int = 5
    max_results_per_set: int = 20
    max_label_chars: int = 160
    max_context_bytes: int = 32768
    ephemeral_only: bool = True
    deterministic_first: bool = True
    allow_model_resolution: bool = True
    freshness: AgentContextFreshnessConfig = field(default_factory=AgentContextFreshnessConfig)
    resolution: AgentContextResolutionConfig = field(default_factory=AgentContextResolutionConfig)
    clarification: AgentContextClarificationConfig = field(default_factory=AgentContextClarificationConfig)
    privacy: AgentContextPrivacyConfig = field(default_factory=AgentContextPrivacyConfig)


@dataclass(frozen=True)
class AgentConfig:
    enabled: bool = True
    max_active_jobs: int = 1
    max_pending_jobs: int = 0
    busy_policy: str = "reject"
    rules_first: bool = True
    allow_automatic_model_execution: bool = False
    allow_general_multi_step_plans: bool = False
    active_execution_timeout_seconds: int = 60
    max_job_wall_seconds: int = 180
    max_recent_job_summaries: int = 20
    max_transition_records_per_job: int = 64
    persist_job_history: bool = False
    events: AgentEventsConfig = field(default_factory=AgentEventsConfig)
    input_ownership: AgentInputOwnershipConfig = field(default_factory=AgentInputOwnershipConfig)
    cancellation: AgentCancellationConfig = field(default_factory=AgentCancellationConfig)
    emergency_stop: AgentEmergencyStopConfig = field(default_factory=AgentEmergencyStopConfig)
    planning: AgentPlanningConfig = field(default_factory=AgentPlanningConfig)
    workflow: AgentWorkflowConfig = field(default_factory=AgentWorkflowConfig)
    retry: AgentRetryConfig = field(default_factory=AgentRetryConfig)
    references: AgentReferencesConfig = field(default_factory=AgentReferencesConfig)
    feedback: AgentFeedbackConfig = field(default_factory=AgentFeedbackConfig)
    context: AgentContextConfig = field(default_factory=AgentContextConfig)


@dataclass(frozen=True)
class NikoConfig:
    schema_version: int
    application: ApplicationConfig
    performance: PerformanceConfig
    ai: AIConfig
    speech_recognition: SpeechRecognitionConfig
    voice: VoiceConfig
    automation: AutomationConfig
    applications: ApplicationsConfig
    window_management: WindowManagementConfig
    input_control: InputControlConfig
    audio: AudioConfig
    display: DisplayConfig
    battery: BatteryConfig
    media: MediaConfig
    power: PowerConfig
    browser: BrowserConfig
    search: SearchConfig
    browser_media: BrowserMediaConfig
    browser_tabs: BrowserTabsConfig
    network: NetworkConfig
    browser_reliability: BrowserReliabilityConfig
    files: FilesConfig
    text_gui: TextGuiConfig
    documents: DocumentsConfig
    workflows: WorkflowsConfig
    brain: BrainConfig
    screen: ScreenConfig
    memory: MemoryConfig
    security: SecurityConfig
    logging: LoggingConfig
    diagnostics: DiagnosticsConfig
    paths: PathsConfig
    shell: ShellConfig
    tools: ToolsConfig
    permissions: PermissionsConfig
    personality: PersonalityConfig = field(default_factory=PersonalityConfig)
    agent: AgentConfig = field(default_factory=AgentConfig)

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable dictionary representation."""
        return asdict(self)


@dataclass(frozen=True)
class EffectiveConfigSnapshot:
    """Validated effective configuration along with resolution metadata."""

    config: NikoConfig
    requested_profile: str
    recommended_hardware_profile: str
    effective_profile: str
    sources: list[str] = field(default_factory=list)
    explicit_overrides: dict[str, Any] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    constraints_applied: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "config": self.config.to_dict(),
            "requested_profile": self.requested_profile,
            "recommended_hardware_profile": self.recommended_hardware_profile,
            "effective_profile": self.effective_profile,
            "sources": list(self.sources),
            "explicit_overrides": dict(self.explicit_overrides),
            "warnings": list(self.warnings),
            "constraints_applied": list(self.constraints_applied),
        }
