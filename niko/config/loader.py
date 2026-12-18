"""TOML configuration loading, nested merging, and typed dataclass construction."""

from __future__ import annotations

import tomllib
from copy import deepcopy
from pathlib import Path
from typing import Any

from niko.config.defaults import SCHEMA_VERSION
from niko.config.errors import (
    ConfigurationNotFoundError,
    ConfigurationParseError,
    UnsupportedSchemaError,
)
from niko.config.schema import (
    AgentCancellationConfig,
    AgentConfig,
    AgentContextClarificationConfig,
    AgentContextConfig,
    AgentContextFreshnessConfig,
    AgentContextPrivacyConfig,
    AgentContextResolutionConfig,
    AgentEmergencyStopConfig,
    AgentEventsConfig,
    AgentFeedbackConfig,
    AgentInputOwnershipConfig,
    AgentPlanningConfig,
    AgentReferencesConfig,
    AgentRetryConfig,
    AgentWorkflowConfig,
    AIConfig,
    AIEvaluationConfig,
    AIGenerationConfig,
    AIPlannerConfig,
    AIRuntimeConfig,
    ApplicationConfig,
    ApplicationsConfig,
    AudioConfig,
    AutomationConfig,
    BatteryConfig,
    BrainConfig,
    BrainPlannerConfig,
    BrainRouterConfig,
    BrowserConfig,
    BrowserMediaConfig,
    BrowserReliabilityConfig,
    BrowserTabsConfig,
    DiagnosticsConfig,
    DisplayConfig,
    DocumentsConfig,
    DocumentsPdfConfig,
    FilesConfig,
    FilesMutationsConfig,
    FilesRootConfig,
    FilesTextBackupsConfig,
    FilesTextConfig,
    InputControlConfig,
    NikoConfig,
    LoggingConfig,
    MediaConfig,
    MemoryConfig,
    NetworkConfig,
    PathsConfig,
    PerformanceConfig,
    PermissionsConfig,
    PersonalityConfig,
    PersonalityInteractionConfig,
    PowerConfig,
    ScreenBrowserConfig,
    ScreenBrowserExecutionConfig,
    ScreenBrowserPrivacyConfig,
    ScreenCaptureConfig,
    ScreenConfig,
    ScreenEvaluationConfig,
    ScreenExecutionConfig,
    ScreenLimitationsConfig,
    ScreenOcrConfig,
    ScreenOcrPreprocessingConfig,
    ScreenOcrPrivacyConfig,
    ScreenPrivacyConfig,
    ScreenTargetingConfig,
    ScreenTargetingPrivacyConfig,
    ScreenUiaConfig,
    ScreenVerificationConfig,
    ScreenVerificationPrivacyConfig,
    SearchConfig,
    SecurityConfig,
    ShellConfig,
    SpeechRecognitionConfig,
    TextGuiConfig,
    ToolsConfig,
    VoiceAudioCoordinationConfig,
    VoiceCaptureConfig,
    VoiceCaptureDiagnosticsConfig,
    VoiceConfig,
    VoiceNormalizationConfig,
    VoiceProvidersConfig,
    VoiceRoutingConfig,
    VoiceSttConfig,
    VoiceSttPrivacyConfig,
    VoiceSttQualityConfig,
    VoiceTtsCacheConfig,
    VoiceTtsCodeSwitchingConfig,
    VoiceTtsConfig,
    VoiceTtsEvaluationConfig,
    VoiceTtsFallbackConfig,
    VoiceTtsInterruptionConfig,
    VoiceTtsKokoroConfig,
    VoiceTtsNormalizationConfig,
    VoiceTtsPiperConfig,
    VoiceTtsPlaybackConfig,
    VoiceTtsPronunciationConfig,
    VoiceTtsQualificationConfig,
    VoiceTtsQueueConfig,
    VoiceTtsResponsesConfig,
    VoiceVadConfig,
    VoiceVoskConfig,
    VoiceWakewordConfig,
    WindowManagementConfig,
    WorkflowsConfig,
)


def deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    """Recursively merge override into a copy of base (dicts merge, lists/scalars replace)."""
    result = deepcopy(base)
    for key, val in override.items():
        if isinstance(val, dict) and isinstance(result.get(key), dict):
            result[key] = deep_merge(result[key], val)
        else:
            result[key] = deepcopy(val)
    return result


def load_toml_file(path: Path, *, required: bool = False) -> dict[str, Any]:
    """Load a TOML file using stdlib tomllib."""
    if not path.is_file():
        if required:
            raise ConfigurationNotFoundError(f"Required configuration file not found: {path.name}")
        return {}
    try:
        with path.open("rb") as fh:
            data = tomllib.load(fh)
    except tomllib.TOMLDecodeError as exc:
        raise ConfigurationParseError(f"Invalid TOML syntax in {path.name}: {exc}") from exc
    except OSError as exc:
        raise ConfigurationParseError(f"Could not read {path.name}: {exc}") from exc

    if "schema_version" in data:
        sv = data["schema_version"]
        if isinstance(sv, bool) or not isinstance(sv, int) or sv != SCHEMA_VERSION:
            raise UnsupportedSchemaError(
                f"Unsupported schema_version '{sv}' in {path.name}; expected {SCHEMA_VERSION}."
            )
    return data


def _build_files_config(raw_files: dict[str, Any]) -> FilesConfig:
    roots_raw = raw_files.get("roots", {})
    roots_typed = {
        str(k).strip().lower(): FilesRootConfig(
            approved=bool(v.get("approved", False)),
            path=str(v.get("path", "")),
            aliases=tuple(str(a) for a in v.get("aliases", ())),
            allow_create_folder=bool(v.get("allow_create_folder", False)),
            allow_create_file=bool(v.get("allow_create_file", False)),
            allow_rename_file=bool(v.get("allow_rename_file", False)),
            allow_rename_folder=bool(v.get("allow_rename_folder", False)),
            allow_content_read=bool(v.get("allow_content_read", False)),
            allow_content_initialize=bool(v.get("allow_content_initialize", False)),
            allow_content_append=bool(v.get("allow_content_append", False)),
            allow_content_replace=bool(v.get("allow_content_replace", False)),
            allow_content_edit=bool(v.get("allow_content_edit", False)),
            allow_document_open=bool(v.get("allow_document_open", False)),
            allow_pdf_extract=bool(v.get("allow_pdf_extract", False)),
        )
        for k, v in roots_raw.items()
    }
    mut_raw = dict(raw_files.get("mutations", {}))
    if "allowed_text_extensions" in mut_raw:
        mut_raw["allowed_text_extensions"] = tuple(str(e).lower() for e in mut_raw["allowed_text_extensions"])
    if "optional_source_extensions" in mut_raw:
        mut_raw["optional_source_extensions"] = tuple(str(e).lower() for e in mut_raw["optional_source_extensions"])
    mutations_typed = FilesMutationsConfig(**mut_raw)

    text_raw = dict(raw_files.get("text", {}))
    backups_raw = dict(text_raw.pop("backups", {}))
    backups_typed = FilesTextBackupsConfig(**backups_raw)
    text_typed = FilesTextConfig(**text_raw, backups=backups_typed)

    params = {k: v for k, v in raw_files.items() if k not in {"roots", "mutations", "text"}}
    return FilesConfig(**params, roots=roots_typed, mutations=mutations_typed, text=text_typed)


def _build_documents_config(raw_docs: dict[str, Any]) -> DocumentsConfig:
    pdf_raw = dict(raw_docs.get("pdf", {}))
    pdf_typed = DocumentsPdfConfig(**pdf_raw)
    params = {k: v for k, v in raw_docs.items() if k != "pdf"}
    return DocumentsConfig(**params, pdf=pdf_typed)


def _build_brain_config(raw_brain: dict[str, Any]) -> BrainConfig:
    r_raw = dict(raw_brain.get("router", {}))
    if "supported_locales" in r_raw:
        r_raw["supported_locales"] = tuple(str(x).lower() for x in r_raw["supported_locales"])
    router_typed = BrainRouterConfig(**r_raw)
    p_raw = dict(raw_brain.get("planner", {}))
    planner_typed = BrainPlannerConfig(**p_raw)
    return BrainConfig(router=router_typed, planner=planner_typed)


def _build_ai_config(raw_ai: dict[str, Any]) -> AIConfig:
    rt_raw = dict(raw_ai.get("runtime", {}))
    gen_raw = dict(raw_ai.get("generation", {}))
    pl_raw = dict(raw_ai.get("planner", {}))
    ev_raw = dict(raw_ai.get("evaluation", {}))
    if "disabled_model_routes" in ev_raw:
        ev_raw["disabled_model_routes"] = tuple(
            str(x).strip().lower() for x in ev_raw["disabled_model_routes"]
        )
    rt_typed = AIRuntimeConfig(**rt_raw)
    gen_typed = AIGenerationConfig(**gen_raw)
    pl_typed = AIPlannerConfig(**pl_raw)
    ev_typed = AIEvaluationConfig(**ev_raw)
    params = {k: v for k, v in raw_ai.items() if k not in {"runtime", "generation", "planner", "evaluation"}}
    return AIConfig(**params, runtime=rt_typed, generation=gen_typed, planner=pl_typed, evaluation=ev_typed)


def _build_voice_config(raw_voice: dict[str, Any]) -> VoiceConfig:
    cap_raw = dict(raw_voice.get("capture", {}))
    diag_raw = dict(cap_raw.pop("diagnostics", {}))
    diag_typed = VoiceCaptureDiagnosticsConfig(**diag_raw)
    cap_typed = VoiceCaptureConfig(**cap_raw, diagnostics=diag_typed)
    vad_raw = dict(raw_voice.get("vad", {}))
    vad_typed = VoiceVadConfig(**vad_raw)
    stt_raw = dict(raw_voice.get("stt", {}))
    priv_raw = dict(stt_raw.pop("privacy", {}))
    qual_raw = dict(stt_raw.pop("quality", {}))
    stt_typed = VoiceSttConfig(
        **stt_raw,
        privacy=VoiceSttPrivacyConfig(**priv_raw),
        quality=VoiceSttQualityConfig(**qual_raw),
    )
    norm_raw = dict(raw_voice.get("normalization", {}))
    if "supported_scripts" in norm_raw:
        norm_raw["supported_scripts"] = tuple(str(x).strip().lower() for x in norm_raw["supported_scripts"])
    norm_typed = VoiceNormalizationConfig(**norm_raw)
    route_raw = dict(raw_voice.get("routing", {}))
    route_typed = VoiceRoutingConfig(**route_raw)
    prov_raw = dict(raw_voice.get("providers", {}))
    prov_typed = VoiceProvidersConfig(**prov_raw)
    vosk_raw = dict(raw_voice.get("vosk", {}))
    vosk_typed = VoiceVoskConfig(**vosk_raw)
    wake_raw = dict(raw_voice.get("wakeword", {}))
    wake_typed = VoiceWakewordConfig(**wake_raw)
    tts_raw = dict(raw_voice.get("tts", {}))
    tts_kokoro_raw = dict(tts_raw.pop("kokoro", {}))
    tts_play_raw = dict(tts_raw.pop("playback", {}))
    tts_norm_raw = dict(tts_raw.pop("normalization", {}))
    tts_cs_raw = dict(tts_raw.pop("code_switching", {}))
    tts_pron_raw = dict(tts_raw.pop("pronunciation", {}))
    tts_resp_raw = dict(tts_raw.pop("responses", {}))
    tts_queue_raw = dict(tts_raw.pop("queue", {}))
    tts_cache_raw = dict(tts_raw.pop("cache", {}))
    tts_int_raw = dict(tts_raw.pop("interruption", {}))
    tts_qual_raw = dict(tts_raw.pop("qualification", {}))
    tts_fb_raw = dict(tts_raw.pop("fallback", {}))
    tts_piper_raw = dict(tts_raw.pop("piper", {}))
    tts_eval_raw = dict(tts_raw.pop("evaluation", {}))
    tts_typed = VoiceTtsConfig(
        **tts_raw,
        kokoro=VoiceTtsKokoroConfig(**tts_kokoro_raw),
        playback=VoiceTtsPlaybackConfig(**tts_play_raw),
        normalization=VoiceTtsNormalizationConfig(**tts_norm_raw),
        code_switching=VoiceTtsCodeSwitchingConfig(**tts_cs_raw),
        pronunciation=VoiceTtsPronunciationConfig(**tts_pron_raw),
        responses=VoiceTtsResponsesConfig(**tts_resp_raw),
        queue=VoiceTtsQueueConfig(**tts_queue_raw),
        cache=VoiceTtsCacheConfig(**tts_cache_raw),
        interruption=VoiceTtsInterruptionConfig(**tts_int_raw),
        qualification=VoiceTtsQualificationConfig(**tts_qual_raw),
        fallback=VoiceTtsFallbackConfig(**tts_fb_raw),
        piper=VoiceTtsPiperConfig(**tts_piper_raw),
        evaluation=VoiceTtsEvaluationConfig(**tts_eval_raw),
    )
    coord_raw = dict(raw_voice.get("audio_coordination", {}))
    coord_typed = VoiceAudioCoordinationConfig(**coord_raw)
    params = {
        k: v
        for k, v in raw_voice.items()
        if k
        not in {
            "capture",
            "vad",
            "stt",
            "normalization",
            "routing",
            "providers",
            "vosk",
            "wakeword",
            "tts",
            "audio_coordination",
        }
    }
    return VoiceConfig(
        **params,
        capture=cap_typed,
        vad=vad_typed,
        stt=stt_typed,
        normalization=norm_typed,
        routing=route_typed,
        providers=prov_typed,
        vosk=vosk_typed,
        wakeword=wake_typed,
        tts=tts_typed,
        audio_coordination=coord_typed,
    )


def _build_screen_config(raw: dict[str, Any]) -> ScreenConfig:
    sc = dict(raw)
    uia_raw = dict(sc.pop("uia", {}))
    priv_raw = dict(sc.pop("privacy", {}))
    exec_raw = dict(sc.pop("execution", {}))
    sb_raw = dict(sc.pop("browser", {}))
    sb_priv_raw = dict(sb_raw.pop("privacy", {}))
    sb_exec_raw = dict(sb_raw.pop("execution", {}))
    cap_raw = dict(sc.pop("capture", {}))
    ocr_raw = dict(sc.pop("ocr", {}))
    ocr_pre_raw = dict(ocr_raw.pop("preprocessing", {}))
    ocr_priv_raw = dict(ocr_raw.pop("privacy", {}))
    tgt_raw = dict(sc.pop("targeting", {}))
    tgt_priv_raw = dict(tgt_raw.pop("privacy", {}))
    ver_raw = dict(sc.pop("verification", {}))
    ver_priv_raw = dict(ver_raw.pop("privacy", {}))
    lim_raw = dict(sc.pop("limitations", {}))
    eval_raw = dict(sc.pop("evaluation", {}))
    return ScreenConfig(
        **sc,
        uia=ScreenUiaConfig(**uia_raw),
        privacy=ScreenPrivacyConfig(**priv_raw),
        execution=ScreenExecutionConfig(**exec_raw),
        browser=ScreenBrowserConfig(
            **sb_raw,
            privacy=ScreenBrowserPrivacyConfig(**sb_priv_raw),
            execution=ScreenBrowserExecutionConfig(**sb_exec_raw),
        ),
        capture=ScreenCaptureConfig(**cap_raw),
        ocr=ScreenOcrConfig(
            **ocr_raw,
            preprocessing=ScreenOcrPreprocessingConfig(**ocr_pre_raw),
            privacy=ScreenOcrPrivacyConfig(**ocr_priv_raw),
        ),
        targeting=ScreenTargetingConfig(
            **tgt_raw,
            privacy=ScreenTargetingPrivacyConfig(**tgt_priv_raw),
        ),
        verification=ScreenVerificationConfig(
            **ver_raw,
            privacy=ScreenVerificationPrivacyConfig(**ver_priv_raw),
        ),
        limitations=ScreenLimitationsConfig(**lim_raw),
        evaluation=ScreenEvaluationConfig(**eval_raw),
    )


def build_config_from_dict(data: dict[str, Any]) -> NikoConfig:
    """Construct an immutable NikoConfig from a validated dictionary."""
    return NikoConfig(
        schema_version=int(data["schema_version"]),
        application=ApplicationConfig(**data["application"]),
        performance=PerformanceConfig(**data["performance"]),
        ai=_build_ai_config(data["ai"]),
        speech_recognition=SpeechRecognitionConfig(**data["speech_recognition"]),
        voice=_build_voice_config(data["voice"]),
        automation=AutomationConfig(**data["automation"]),
        applications=ApplicationsConfig(**data["applications"]),
        window_management=WindowManagementConfig(**data["window_management"]),
        input_control=InputControlConfig(**data["input_control"]),
        audio=AudioConfig(**data["audio"]),
        display=DisplayConfig(**data["display"]),
        battery=BatteryConfig(**data["battery"]),
        media=MediaConfig(**data["media"]),
        power=PowerConfig(**data["power"]),
        browser=BrowserConfig(**data["browser"]),
        search=SearchConfig(**data["search"]),
        browser_media=BrowserMediaConfig(**data["browser_media"]),
        browser_tabs=BrowserTabsConfig(**data["browser_tabs"]),
        network=NetworkConfig(**data["network"]),
        browser_reliability=BrowserReliabilityConfig(**data["browser_reliability"]),
        files=_build_files_config(data["files"]),
        text_gui=TextGuiConfig(**data["text_gui"]),
        documents=_build_documents_config(data["documents"]),
        workflows=WorkflowsConfig(**data["workflows"]),
        brain=_build_brain_config(data["brain"]),
        screen=_build_screen_config(data["screen"]),
        memory=MemoryConfig(**data["memory"]),
        security=SecurityConfig(**data["security"]),
        logging=LoggingConfig(**data["logging"]),
        diagnostics=DiagnosticsConfig(**data["diagnostics"]),
        paths=PathsConfig(**data["paths"]),
        shell=ShellConfig(**data["shell"]),
        tools=ToolsConfig(**data["tools"]),
        permissions=PermissionsConfig(**data["permissions"]),
        personality=PersonalityConfig(
            **{k: v for k, v in data.get("personality", {}).items() if k != "interaction"},
            interaction=PersonalityInteractionConfig(**data.get("personality", {}).get("interaction", {})),
        ),
        agent=_build_agent_config(data.get("agent", {})),
    )


def _build_agent_config(raw: dict[str, Any]) -> AgentConfig:
    ag = dict(raw)
    ev = dict(ag.pop("events", {}))
    io = dict(ag.pop("input_ownership", {}))
    can = dict(ag.pop("cancellation", {}))
    es = dict(ag.pop("emergency_stop", {}))
    pl = dict(ag.pop("planning", {}))
    wf = dict(ag.pop("workflow", {}))
    rt = dict(ag.pop("retry", {}))
    rf = dict(ag.pop("references", {}))
    fb = dict(ag.pop("feedback", {}))
    ctx = dict(ag.pop("context", {}))
    ctx_fr = dict(ctx.pop("freshness", {}))
    ctx_rs = dict(ctx.pop("resolution", {}))
    ctx_cl = dict(ctx.pop("clarification", {}))
    ctx_pr = dict(ctx.pop("privacy", {}))
    return AgentConfig(
        **ag,
        events=AgentEventsConfig(**ev),
        input_ownership=AgentInputOwnershipConfig(**io),
        cancellation=AgentCancellationConfig(**can),
        emergency_stop=AgentEmergencyStopConfig(**es),
        planning=AgentPlanningConfig(**pl),
        workflow=AgentWorkflowConfig(**wf),
        retry=AgentRetryConfig(**rt),
        references=AgentReferencesConfig(**rf),
        feedback=AgentFeedbackConfig(**fb),
        context=AgentContextConfig(
            **ctx,
            freshness=AgentContextFreshnessConfig(**ctx_fr),
            resolution=AgentContextResolutionConfig(**ctx_rs),
            clarification=AgentContextClarificationConfig(**ctx_cl),
            privacy=AgentContextPrivacyConfig(**ctx_pr),
        ),
    )
