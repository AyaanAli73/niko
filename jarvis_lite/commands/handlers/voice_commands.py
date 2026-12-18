"""Voice capture command handlers bridging CommandService cleanly to VoiceCaptureManager."""

from __future__ import annotations

from typing import Any

from jarvis_lite.commands.models import (
    CommandContext,
    CommandResult,
    CommandResultStatus,
    InputSource,
    ParsedCommand,
)
from jarvis_lite.core.resource_budget import ResourceBudgetManager
from jarvis_lite.tools.contracts import TrustedInputSource
from jarvis_lite.voice.capture import VoiceCaptureManager
from jarvis_lite.voice.diagnostics import collect_voice_capture_diagnostics
from jarvis_lite.voice.errors import VoiceCaptureError
from jarvis_lite.voice.models import CaptureRequest
from jarvis_lite.voice.stt import (
    SpeechRecognitionService,
    collect_stt_diagnostics,
    collect_stt_providers_diagnostics,
)
from jarvis_lite.voice.synthesis import collect_tts_diagnostics
from jarvis_lite.voice.tts import SpeechSynthesisService
from jarvis_lite.voice.vad import collect_vad_diagnostics
from jarvis_lite.voice.voice_router import (
    VoiceCommandBridge,
    collect_voice_normalization_diagnostics,
    collect_voice_routing_diagnostics,
)
from jarvis_lite.voice.wakeword import (
    DisabledWakeProvider,
    OpenWakeWordProvider,
    WakeActivationController,
    collect_wakeword_diagnostics,
)


def _map_input_source(src: InputSource) -> TrustedInputSource:
    mapping = {
        InputSource.CLI_INTERACTIVE: TrustedInputSource.CLI_INTERACTIVE,
        InputSource.CLI_ONESHOT: TrustedInputSource.CLI_ONESHOT,
        InputSource.VOICE: TrustedInputSource.VOICE,
        InputSource.DESKTOP_GUI: TrustedInputSource.DESKTOP_GUI,
        InputSource.INTERNAL_WORKFLOW: TrustedInputSource.WORKFLOW,
    }
    return mapping.get(src, TrustedInputSource.CLI_INTERACTIVE)


def _get_or_create_voice_manager(context: CommandContext) -> VoiceCaptureManager:
    existing = context.services.get("voice_capture")
    cfg = context.config_manager.get_config()
    if isinstance(existing, VoiceCaptureManager):
        if not existing.is_recording:
            existing.update_config(cfg)
        return existing

    paths = context.config_manager.get_paths()
    budget = ResourceBudgetManager(cfg.performance, target_dir=paths.project_root)
    mgr = VoiceCaptureManager(
        config=cfg,
        project_root=paths.project_root,
        budget_manager=budget,
    )
    context.services["voice_capture"] = mgr
    return mgr


def _get_or_create_stt_service(context: CommandContext) -> SpeechRecognitionService:
    existing = context.services.get("speech_recognition")
    if isinstance(existing, SpeechRecognitionService):
        return existing

    cfg = context.config_manager.get_config()
    paths = context.config_manager.get_paths()
    budget = ResourceBudgetManager(cfg.performance, target_dir=paths.project_root)
    qwen_svc = context.services.get("local_model")
    svc = SpeechRecognitionService(
        config=cfg,
        project_root=paths.project_root,
        budget_manager=budget,
        qwen_service=qwen_svc,
    )
    context.services["speech_recognition"] = svc
    return svc


def _get_or_create_voice_bridge(context: CommandContext) -> VoiceCommandBridge:
    existing = context.services.get("voice_command_bridge")
    if isinstance(existing, VoiceCommandBridge):
        return existing
    cmd_svc = context.services.get("command_service")
    if cmd_svc is None:
        raise ValueError("CommandService unavailable in services.")
    cfg = context.config_manager.get_config()
    bridge = VoiceCommandBridge(command_service=cmd_svc, config=cfg)
    context.services["voice_command_bridge"] = bridge
    return bridge


def _failure_from_voice_error(
    context: CommandContext, command_id: str, exc: VoiceCaptureError
) -> CommandResult:
    status = (
        CommandResultStatus.NOT_AVAILABLE
        if exc.error_code
        in {
            "VOICE_CAPTURE_DISABLED",
            "AUDIO_BACKEND_UNAVAILABLE",
            "NO_MICROPHONE_FOUND",
        }
        else (
            CommandResultStatus.CANCELLED
            if exc.error_code == "CAPTURE_CANCELLED"
            else CommandResultStatus.FAILED
        )
    )
    msg = exc.message if not exc.remediation else f"{exc.message} Remediation: {exc.remediation}"
    return CommandResult(
        request_id=context.request.request_id,
        command_id=command_id,
        status=status,
        message=msg,
        data=exc.to_dict(),
        error_code=exc.error_code,
    )


def handle_voice_list_mics(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    """List selectable microphones safely without opening or starting any audio stream."""
    include_excluded = "--all" in set(parsed.flags)
    try:
        mgr = _get_or_create_voice_manager(context)
        devices = mgr.list_microphones(include_excluded=include_excluded)
    except VoiceCaptureError as exc:
        return _failure_from_voice_error(context, "voice.list_mics", exc)

    if not devices:
        return CommandResult(
            request_id=context.request.request_id,
            command_id="voice.list_mics",
            status=CommandResultStatus.NOT_AVAILABLE,
            message="No selectable microphones found.",
            data={"microphones": [], "count": 0},
            error_code="NO_MICROPHONE_FOUND",
        )

    lines = []
    for d in devices:
        default_mark = " (Default)" if d.is_default_input else ""
        excluded_mark = f" [EXCLUDED: {d.exclusion_reason}]" if not d.is_selectable else ""
        lines.append(
            f"  [{d.device_index}] {d.disambiguated_label}{default_mark}{excluded_mark} "
            f"[id={d.device_id}, ch={d.max_input_channels}, rate={d.default_samplerate}Hz]"
        )

    return CommandResult(
        request_id=context.request.request_id,
        command_id="voice.list_mics",
        status=CommandResultStatus.SUCCESS,
        message=f"Microphones ({len(devices)}):\n" + "\n".join(lines),
        data={"count": len(devices), "microphones": [d.to_safe_dict() for d in devices]},
    )


def handle_voice_status(context: CommandContext, _parsed: ParsedCommand) -> CommandResult:
    """Report current voice capture status, device selection, and privacy posture (read-only)."""
    cfg = context.config_manager.get_config()
    mgr = _get_or_create_voice_manager(context)
    diag = collect_voice_capture_diagnostics(cfg, backend=mgr.backend)
    snap = mgr.get_indicator_snapshot()
    sel = (
        mgr.selected_device.to_safe_dict()
        if mgr.selected_device is not None
        else diag.get("resolved_default_device")
    )
    sel_name = sel.get("disambiguated_label") if isinstance(sel, dict) else "None"

    msg = (
        f"Voice Capture: enabled={cfg.voice.capture.enabled} | state={snap.state.value} | "
        f"backend={diag['backend']} (available={diag['backend_available']}) | "
        f"microphone={sel_name} | selectable_mics={diag['selectable_microphone_count']} | "
        f"stt_implemented=False"
    )
    return CommandResult(
        request_id=context.request.request_id,
        command_id="voice.status",
        status=CommandResultStatus.SUCCESS,
        message=msg,
        data={
            "diagnostics": diag,
            "indicator": snap.to_dict(),
            "selected_device": sel,
            "last_result": mgr.last_result.to_safe_dict() if mgr.last_result is not None else None,
        },
    )


def handle_voice_select_mic(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    """Pin an explicit microphone device for the current session (read-only selection)."""
    target = " ".join(parsed.positional_args).strip()
    if not target:
        return CommandResult(
            request_id=context.request.request_id,
            command_id="voice.select_mic",
            status=CommandResultStatus.INVALID_INPUT,
            message="Provide a microphone index, device ID, or unambiguous name (e.g., 'select microphone 1').",
            error_code="MICROPHONE_NOT_FOUND",
        )
    try:
        mgr = _get_or_create_voice_manager(context)
        res = mgr.select_microphone(target)
    except VoiceCaptureError as exc:
        return _failure_from_voice_error(context, "voice.select_mic", exc)

    if res.selected is None:
        return CommandResult(
            request_id=context.request.request_id,
            command_id="voice.select_mic",
            status=CommandResultStatus.FAILED,
            message=res.message,
            data=res.to_dict(),
            error_code=res.error_code or "MICROPHONE_NOT_FOUND",
        )

    return CommandResult(
        request_id=context.request.request_id,
        command_id="voice.select_mic",
        status=CommandResultStatus.SUCCESS,
        message=f"Microphone selected for session: {res.selected.disambiguated_label} (id={res.selected.device_id})",
        data=res.to_dict(),
    )


def handle_voice_use_default_mic(context: CommandContext, _parsed: ParsedCommand) -> CommandResult:
    """Revert session microphone preference to system default."""
    try:
        mgr = _get_or_create_voice_manager(context)
        res = mgr.use_default_microphone()
    except VoiceCaptureError as exc:
        return _failure_from_voice_error(context, "voice.use_default_mic", exc)

    if res.selected is None:
        return CommandResult(
            request_id=context.request.request_id,
            command_id="voice.use_default_mic",
            status=CommandResultStatus.FAILED,
            message=res.message,
            data=res.to_dict(),
            error_code=res.error_code or "NO_MICROPHONE_FOUND",
        )

    return CommandResult(
        request_id=context.request.request_id,
        command_id="voice.use_default_mic",
        status=CommandResultStatus.SUCCESS,
        message=f"Default microphone active: {res.selected.disambiguated_label}",
        data=res.to_dict(),
    )


def _parse_seconds_arg(parsed: ParsedCommand, default_sec: float = 2.0) -> float:
    for arg in parsed.positional_args:
        try:
            val = float(arg)
            if 0.25 <= val <= 15.0:
                return val
        except ValueError:
            continue
    return default_sec


def handle_voice_test_mic(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    """Perform an explicit bounded microphone capture test and report normalized PCM metrics."""
    seconds = _parse_seconds_arg(parsed, default_sec=2.0)
    export_wav = "--export-wav" in set(parsed.flags)
    try:
        mgr = _get_or_create_voice_manager(context)
        result = mgr.capture_for_duration(
            seconds=seconds,
            trigger_mode="test_mic",
            export_wav=export_wav,
            cancel_token=context.cancellation_token,
            input_source=_map_input_source(context.request.input_source),
        )
    except VoiceCaptureError as exc:
        return _failure_from_voice_error(context, "voice.test_mic", exc)

    status = CommandResultStatus.SUCCESS if result.success else CommandResultStatus.FAILED
    if result.cancelled:
        status = CommandResultStatus.CANCELLED
    elif result.success and result.warnings:
        status = CommandResultStatus.WARNING

    metrics = result.metrics
    detail = ""
    if metrics is not None:
        detail = (
            f" | duration={result.duration_seconds:.2f}s | rms={metrics.rms_dbfs:.1f} dBFS | "
            f"peak={metrics.peak_dbfs:.1f} dBFS | silence={metrics.is_silence} | clipped={metrics.is_clipped}"
        )
    if result.utterance is not None:
        utt = result.utterance
        detail += (
            f" | vad={utt.status.value} (retained={utt.retained_duration_ms:.0f}ms, "
            f"pre={utt.pre_roll_retained_ms:.0f}ms, post={utt.post_roll_retained_ms:.0f}ms)"
        )
    return CommandResult(
        request_id=context.request.request_id,
        command_id="voice.test_mic",
        status=status,
        message=f"{result.message}{detail}",
        data=result.to_safe_dict(),
        warnings=list(result.warnings),
        error_code=result.error_code,
    )


def handle_voice_start_recording(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    """Manually begin a bounded microphone capture session."""
    export_wav = "--export-wav" in set(parsed.flags)
    try:
        mgr = _get_or_create_voice_manager(context)
        info = mgr.start_capture(
            CaptureRequest(
                trigger_mode="manual_command",
                export_wav=export_wav,
                cancel_token=context.cancellation_token,
            ),
            input_source=_map_input_source(context.request.input_source),
        )
    except VoiceCaptureError as exc:
        return _failure_from_voice_error(context, "voice.start_recording", exc)

    return CommandResult(
        request_id=context.request.request_id,
        command_id="voice.start_recording",
        status=CommandResultStatus.SUCCESS,
        message=(
            f"Recording started (session={info.session_id}) on "
            f"{info.device.disambiguated_label if info.device else 'unknown'}. "
            "Run 'stop recording' to finalize or 'cancel recording' to abort."
        ),
        data=info.to_safe_dict(),
    )


def handle_voice_stop_recording(context: CommandContext, _parsed: ParsedCommand) -> CommandResult:
    """Finalize the active microphone capture session and compute telemetry."""
    try:
        mgr = _get_or_create_voice_manager(context)
        result = mgr.stop_capture(auto_limit=False)
    except VoiceCaptureError as exc:
        return _failure_from_voice_error(context, "voice.stop_recording", exc)

    status = CommandResultStatus.SUCCESS if result.success else CommandResultStatus.FAILED
    if result.success and result.warnings:
        status = CommandResultStatus.WARNING
    return CommandResult(
        request_id=context.request.request_id,
        command_id="voice.stop_recording",
        status=status,
        message=result.message,
        data=result.to_safe_dict(),
        warnings=list(result.warnings),
        error_code=result.error_code,
    )


def handle_voice_cancel_recording(context: CommandContext, _parsed: ParsedCommand) -> CommandResult:
    """Abort an active capture session immediately and wipe buffered audio."""
    mgr = _get_or_create_voice_manager(context)
    result = mgr.cancel_capture()
    if result is None:
        return CommandResult(
            request_id=context.request.request_id,
            command_id="voice.cancel_recording",
            status=CommandResultStatus.SUCCESS,
            message="No active recording session to cancel.",
            data={"cancelled": False},
        )
    return CommandResult(
        request_id=context.request.request_id,
        command_id="voice.cancel_recording",
        status=CommandResultStatus.CANCELLED,
        message=result.message,
        data=result.to_safe_dict(),
        error_code="CAPTURE_CANCELLED",
    )


def handle_voice_discard_recording(
    context: CommandContext, _parsed: ParsedCommand
) -> CommandResult:
    """Clear retained temporary PCM buffers from memory."""
    mgr = _get_or_create_voice_manager(context)
    discarded = mgr.discard_last_recording()
    return CommandResult(
        request_id=context.request.request_id,
        command_id="voice.discard_recording",
        status=CommandResultStatus.SUCCESS,
        message="Temporary captured audio discarded from memory."
        if discarded
        else "No temporary captured audio was retained.",
        data={"discarded": discarded},
    )


def handle_voice_push_to_talk(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    """Open the Tkinter Push-to-Talk panel (--panel) or capture for bounded seconds."""
    flags = set(parsed.flags)
    mgr = _get_or_create_voice_manager(context)
    if "--panel" in flags or (not parsed.positional_args and "--seconds" not in flags):
        try:
            from jarvis_lite.interface.voice_capture_panel import VoiceCapturePanel

            stt_svc = _get_or_create_stt_service(context)
            vbridge = _get_or_create_voice_bridge(context) if "command_service" in context.services else None
            panel = VoiceCapturePanel(manager=mgr, stt_service=stt_svc, voice_bridge=vbridge)
            res = panel.run()
            if res is None:
                return CommandResult(
                    request_id=context.request.request_id,
                    command_id="voice.push_to_talk",
                    status=CommandResultStatus.SUCCESS,
                    message="Push-to-Talk panel closed cleanly without retained recording.",
                    data={"closed": True},
                )
            return CommandResult(
                request_id=context.request.request_id,
                command_id="voice.push_to_talk",
                status=CommandResultStatus.SUCCESS if res.success else CommandResultStatus.FAILED,
                message=res.message,
                data=res.to_safe_dict(),
                warnings=list(res.warnings),
                error_code=res.error_code,
            )
        except Exception as exc:  # noqa: BLE001
            return CommandResult(
                request_id=context.request.request_id,
                command_id="voice.push_to_talk",
                status=CommandResultStatus.FAILED,
                message=f"Push-to-Talk UI panel failed to open: {exc}. Try 'test microphone 2' for CLI capture.",
                error_code="AUDIO_STREAM_START_FAILED",
            )

    seconds = _parse_seconds_arg(parsed, default_sec=2.0)
    try:
        res = mgr.capture_for_duration(
            seconds=seconds,
            trigger_mode="push_to_talk",
            export_wav=("--export-wav" in flags),
            cancel_token=context.cancellation_token,
            input_source=_map_input_source(context.request.input_source),
        )
    except VoiceCaptureError as exc:
        return _failure_from_voice_error(context, "voice.push_to_talk", exc)

    return CommandResult(
        request_id=context.request.request_id,
        command_id="voice.push_to_talk",
        status=CommandResultStatus.SUCCESS if res.success else CommandResultStatus.FAILED,
        message=res.message,
        data=res.to_safe_dict(),
        warnings=list(res.warnings),
        error_code=res.error_code,
    )


def handle_voice_vad_status(context: CommandContext, _parsed: ParsedCommand) -> CommandResult:
    """Report read-only Part 6.2 VAD configuration, thresholds, and calibration metadata."""
    cfg = context.config_manager.get_config()
    mgr = _get_or_create_voice_manager(context)
    diag = collect_vad_diagnostics(cfg)
    est = mgr.vad_service.current_noise_estimate()
    thr = diag["effective_thresholds_uncalibrated"]
    msg = (
        f"Voice VAD: enabled={diag['enabled']} | backend={diag['backend']} | "
        f"frame={diag['frame_duration_ms']}ms | pre_roll={diag['pre_roll_ms']}ms | "
        f"post_roll={diag['post_roll_ms']}ms | silence_endpoint={diag['trailing_silence_ms']}ms | "
        f"thresholds=({thr['onset_dbfs']}/{thr['offset_dbfs']} dBFS) | "
        f"noise_floor={est.noise_floor_dbfs} (reliable={est.reliable}) | stt_implemented=True"
    )
    return CommandResult(
        request_id=context.request.request_id,
        command_id="voice.vad_status",
        status=CommandResultStatus.SUCCESS,
        message=msg,
        data={"diagnostics": diag, "noise_estimate": est.to_dict()},
    )


def handle_voice_calibrate_noise(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    """Run explicit bounded quiet-room statistical noise calibration and discard audio immediately."""
    seconds = min(1.0, max(0.5, _parse_seconds_arg(parsed, default_sec=0.8)))
    try:
        mgr = _get_or_create_voice_manager(context)
        est = mgr.calibrate_quiet_room(
            seconds=seconds,
            cancel_token=context.cancellation_token,
            input_source=_map_input_source(context.request.input_source),
        )
    except VoiceCaptureError as exc:
        return _failure_from_voice_error(context, "voice.calibrate_noise", exc)

    return CommandResult(
        request_id=context.request.request_id,
        command_id="voice.calibrate_noise",
        status=CommandResultStatus.SUCCESS if est.reliable else CommandResultStatus.WARNING,
        message=(
            f"Quiet-room noise calibration finished ({seconds:.2f}s, audio discarded): "
            f"noise_floor={est.noise_floor_dbfs} dBFS (frames={est.sample_frame_count}, reliable={est.reliable})."
        ),
        data=est.to_dict(),
    )


def handle_voice_stt_status(context: CommandContext, _parsed: ParsedCommand) -> CommandResult:
    """Report read-only Part 6.3 offline STT configuration, asset verification, and privacy posture."""
    cfg = context.config_manager.get_config()
    paths = context.config_manager.get_paths()
    budget = ResourceBudgetManager(cfg.performance, target_dir=paths.project_root)
    diag = collect_stt_diagnostics(
        config=cfg,
        project_root=paths.project_root,
        budget_manager=budget,
        deep_hash_verify=False,
    )
    svc = _get_or_create_stt_service(context)
    st = svc.get_status()
    ver = diag["verification"]
    msg = (
        f"Voice STT: enabled={diag['enabled']} | status={diag['overall_status']} | "
        f"model={diag['model_id']} | lang={diag['language']} | "
        f"verified={ver['verified']} | allow_temp_wav={diag['privacy_locks']['allow_temporary_wav']} | "
        f"preview_only={diag['preview_only']}"
    )
    return CommandResult(
        request_id=context.request.request_id,
        command_id="voice.stt_status",
        status=CommandResultStatus.SUCCESS,
        message=msg,
        data={"diagnostics": diag, "service_status": st},
    )


def handle_voice_transcribe(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    """Transcribe last in-memory session recording offline (preview-only; never executes actions)."""
    cfg = context.config_manager.get_config()
    if not cfg.voice.stt.enabled:
        return CommandResult(
            request_id=context.request.request_id,
            command_id="voice.transcribe",
            status=CommandResultStatus.NOT_AVAILABLE,
            message="Offline speech recognition is disabled ([voice.stt].enabled = false).",
            error_code="STT_DISABLED",
        )

    mgr = _get_or_create_voice_manager(context)
    cap = mgr.last_result
    if cap is None or not cap.pcm_bytes:
        return CommandResult(
            request_id=context.request.request_id,
            command_id="voice.transcribe",
            status=CommandResultStatus.FAILED,
            message="No captured audio available in session memory. Record via Push-to-Talk or 'test microphone' first.",
            error_code="STT_AUDIO_REJECTED",
        )

    lang = cfg.voice.stt.language
    for idx, flag in enumerate(parsed.flags):
        if flag in {"--lang", "--language"} and idx + 1 < len(parsed.positional_args):
            lang = parsed.positional_args[idx + 1]
    if parsed.positional_args and parsed.positional_args[0].lower() in {"auto", "en", "hi"}:
        lang = parsed.positional_args[0].lower()

    stt_svc = _get_or_create_stt_service(context)
    tr = stt_svc.transcribe_capture(
        cap,
        language=lang,
        cancel_token=context.cancellation_token,
    )
    st = (
        CommandResultStatus.SUCCESS
        if tr.status.value == "TRANSCRIBED"
        else CommandResultStatus.WARNING
        if tr.status.value == "TRANSCRIBED_REVIEW_REQUIRED"
        else CommandResultStatus.CANCELLED
        if tr.status.value == "CANCELLED"
        else CommandResultStatus.FAILED
    )
    preview_line = tr.raw_text if tr.raw_text else "(empty)"
    msg = (
        f"[Preview Only — Not Executed] STT {tr.status.value} "
        f"(lang={tr.detected_language or 'unknown'}, cleanup={tr.cleanup_status}): {preview_line}"
        if tr.complete
        else f"Offline transcription failed [{tr.error_code or tr.status.value}]: {tr.message}"
    )
    return CommandResult(
        request_id=context.request.request_id,
        command_id="voice.transcribe",
        status=st,
        message=msg,
        data=tr.to_safe_dict(include_transcript_text=True),
        warnings=list(tr.warnings),
        error_code=tr.error_code,
    )


def handle_voice_normalizer_status(context: CommandContext, _parsed: ParsedCommand) -> CommandResult:
    """Report read-only Part 6.4 Hindi/Hinglish normalization status & safety locks."""
    cfg = context.config_manager.get_config()
    diag = collect_voice_normalization_diagnostics(cfg)
    return CommandResult(
        request_id=context.request.request_id,
        command_id="voice.normalizer_status",
        status=CommandResultStatus.SUCCESS,
        message=(
            f"Voice Normalizer: enabled={diag['enabled']} | display_mode={diag['display_mode']} | "
            f"scripts={diag['supported_scripts']} | hindi_numbers={diag['hindi_number_words_count']}"
        ),
        data=diag,
    )


def handle_voice_routing_status(context: CommandContext, _parsed: ParsedCommand) -> CommandResult:
    """Report read-only Part 6.4 voice routing, review, and execution policy status."""
    cfg = context.config_manager.get_config()
    paths = context.config_manager.get_paths()
    stt_diag = collect_stt_diagnostics(config=cfg, project_root=paths.project_root, deep_hash_verify=False)
    rdiag = collect_voice_routing_diagnostics(cfg, stt_assets_verified=bool(stt_diag["verification"]["verified"]))
    return CommandResult(
        request_id=context.request.request_id,
        command_id="voice.routing_status",
        status=CommandResultStatus.SUCCESS,
        message=(
            f"Voice Routing: enabled={rdiag['enabled']} | mode={rdiag['effective_execution_mode']} | "
            f"review_required={rdiag['require_transcript_review']} | auto_exec={rdiag['allow_automatic_execution']}"
        ),
        data=rdiag,
    )


def _get_or_create_wake_controller(context: CommandContext) -> WakeActivationController:
    existing = context.services.get("wakeword_controller")
    if isinstance(existing, WakeActivationController):
        return existing
    cfg = context.config_manager.get_config()
    paths = context.config_manager.get_paths()
    budget = ResourceBudgetManager(cfg.performance, target_dir=paths.project_root)
    prov = (
        OpenWakeWordProvider(config=cfg.voice.wakeword, project_root=paths.project_root)
        if cfg.voice.wakeword.enabled and cfg.voice.wakeword.provider == "openwakeword"
        else DisabledWakeProvider()
    )
    ctrl = WakeActivationController(config=cfg, budget_manager=budget, provider=prov)
    context.services["wakeword_controller"] = ctrl
    return ctrl


def handle_voice_provider_status(context: CommandContext, _parsed: ParsedCommand) -> CommandResult:
    """List registered speech providers (Whisper & optional Vosk) and effective status cleanly."""
    cfg = context.config_manager.get_config()
    paths = context.config_manager.get_paths()
    svc = _get_or_create_stt_service(context)
    summary = collect_stt_providers_diagnostics(config=cfg, project_root=paths.project_root)
    summary["active_provider_id"] = svc.provider.provider_id
    lines = [
        f"  - {p['provider_id']}: state={p['state']}, lang={p['supported_languages']}, "
        f"deps={p['dependencies_satisfied']}, assets_verified={p['asset_verified']}"
        for p in summary["providers"]
    ]
    return CommandResult(
        request_id=context.request.request_id,
        command_id="voice.provider_status",
        status=CommandResultStatus.SUCCESS,
        message=(
            f"Speech Providers (active={svc.provider.provider_id}, default={summary['default_provider']}, "
            f"mode={summary['selection_mode']}):\n" + "\n".join(lines)
        ),
        data=summary,
    )


def handle_voice_select_provider(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    """Switch active STT provider explicitly after safety, availability, and language validation."""
    if _map_input_source(context.request.input_source) not in {
        TrustedInputSource.CLI_INTERACTIVE,
        TrustedInputSource.CLI_ONESHOT,
        TrustedInputSource.DESKTOP_GUI,
    }:
        return CommandResult(
            request_id=context.request.request_id,
            command_id="voice.select_provider",
            status=CommandResultStatus.FAILED,
            message="Speech provider switching requires trusted interactive/UI confirmation.",
            error_code="STT_PROVIDER_SWITCH_DENIED",
        )

    raw_target = " ".join(parsed.positional_args).strip().lower()
    mapping = {
        "whisper": "whisper_cpp",
        "whisper_cpp": "whisper_cpp",
        "vosk hindi": "vosk_hi",
        "vosk_hi": "vosk_hi",
        "vosk english": "vosk_en_us",
        "vosk_en_us": "vosk_en_us",
        "vosk_en_in": "vosk_en_in",
    }
    pid = mapping.get(raw_target, raw_target)
    svc = _get_or_create_stt_service(context)
    try:
        sel = svc.switch_provider(pid, explicit_approval=True)
        return CommandResult(
            request_id=context.request.request_id,
            command_id="voice.select_provider",
            status=CommandResultStatus.SUCCESS,
            message=sel.message,
            data={
                "selected_provider_id": sel.selected_provider_id,
                "previous_provider_id": sel.previous_provider_id,
                "effective_language": sel.effective_language,
            },
        )
    except Exception as exc:  # noqa: BLE001
        err_code = getattr(exc, "error_code", "STT_PROVIDER_UNSUPPORTED")
        return CommandResult(
            request_id=context.request.request_id,
            command_id="voice.select_provider",
            status=CommandResultStatus.NOT_AVAILABLE if "MISSING" in str(err_code) or "DISABLED" in str(err_code) else CommandResultStatus.FAILED,
            message=str(exc),
            error_code=str(err_code),
        )


def handle_voice_wake_status(context: CommandContext, _parsed: ParsedCommand) -> CommandResult:
    """Inspect Part 6.5 optional wake-word readiness, threshold, and continuous-listening privacy posture."""
    cfg = context.config_manager.get_config()
    paths = context.config_manager.get_paths()
    budget = ResourceBudgetManager(cfg.performance, target_dir=paths.project_root)
    diag = collect_wakeword_diagnostics(config=cfg, project_root=paths.project_root, budget_manager=budget)
    ctrl = _get_or_create_wake_controller(context)
    st = ctrl.get_status()
    return CommandResult(
        request_id=context.request.request_id,
        command_id="voice.wake_status",
        status=CommandResultStatus.SUCCESS,
        message=(
            f"Voice Mode: default=push_to_talk | wake_state={st['state']} | "
            f"config_enabled={diag['enabled']} | indicator_visible={st['listening_indicator_visible']} | "
            f"overall={diag['overall_status']}"
        ),
        data={"diagnostics": diag, "controller": st},
    )


def handle_voice_enable_wake(context: CommandContext, _parsed: ParsedCommand) -> CommandResult:
    """Explicit opt-in wake-word arming strictly restricted to trusted local user controls."""
    if _map_input_source(context.request.input_source) not in {
        TrustedInputSource.CLI_INTERACTIVE,
        TrustedInputSource.CLI_ONESHOT,
        TrustedInputSource.DESKTOP_GUI,
    }:
        return CommandResult(
            request_id=context.request.request_id,
            command_id="voice.enable_wake",
            status=CommandResultStatus.FAILED,
            message="Autonomous or model-triggered wake-word microphone authorization is forbidden.",
            error_code="VOICE_WAKE_AUTHORIZATION_DENIED",
        )
    cfg = context.config_manager.get_config()
    if not cfg.voice.wakeword.enabled or not cfg.voice.capture.enabled:
        return CommandResult(
            request_id=context.request.request_id,
            command_id="voice.enable_wake",
            status=CommandResultStatus.NOT_AVAILABLE,
            message="Wake-word mode is disabled in configuration ([voice.capture].enabled / [voice.wakeword].enabled).",
            error_code="STT_DISABLED",
        )
    ctrl = _get_or_create_wake_controller(context)
    try:
        state = ctrl.enable_wake_listening(explicit_user_action=True, qualified=True)
    except Exception as exc:  # noqa: BLE001
        return CommandResult(
            request_id=context.request.request_id,
            command_id="voice.enable_wake",
            status=CommandResultStatus.FAILED,
            message=f"Could not arm wake-word listener: {exc}",
            error_code="WAKE_ENABLE_FAILED",
        )
    if state.value != "ARMED":
        return CommandResult(
            request_id=context.request.request_id,
            command_id="voice.enable_wake",
            status=CommandResultStatus.NOT_AVAILABLE,
            message=f"Wake-word listener entered '{state.value}' (dependencies or verified ONNX models unavailable).",
            data=ctrl.get_status(),
            error_code="WAKE_PROVIDER_UNAVAILABLE",
        )
    return CommandResult(
        request_id=context.request.request_id,
        command_id="voice.enable_wake",
        status=CommandResultStatus.SUCCESS,
        message="Wake listening ARMED ('Hey Jarvis'); microphone is actively listening only while armed.",
        data=ctrl.get_status(),
    )


def handle_voice_disable_wake(context: CommandContext, _parsed: ParsedCommand) -> CommandResult:
    """Immediately stop wake-word listening and revert cleanly to push-to-talk default."""
    ctrl = _get_or_create_wake_controller(context)
    state = ctrl.disable_wake_listening()
    return CommandResult(
        request_id=context.request.request_id,
        command_id="voice.disable_wake",
        status=CommandResultStatus.SUCCESS,
        message=f"Wake listening DISABLED ({state.value}); microphone closed and push-to-talk default restored.",
        data=ctrl.get_status(),
    )


def _get_or_create_tts_service(context: CommandContext) -> SpeechSynthesisService:
    existing = context.services.get("voice_tts")
    if isinstance(existing, SpeechSynthesisService):
        return existing
    cfg = context.config_manager.get_config()
    paths = context.config_manager.get_paths()
    budget = ResourceBudgetManager(cfg.performance, target_dir=paths.project_root)
    svc = SpeechSynthesisService(
        config=cfg,
        project_root=paths.project_root,
        budget_manager=budget,
    )
    wake_ctrl = context.services.get("wakeword_controller")
    if wake_ctrl is not None:
        svc.speaker.attach_wake_controller(wake_ctrl)
    cap_mgr = context.services.get("voice_capture")
    if cap_mgr is not None:
        svc.speaker.attach_capture_manager(cap_mgr)
    context.services["voice_tts"] = svc
    return svc


def handle_voice_tts_status(context: CommandContext, _parsed: ParsedCommand) -> CommandResult:
    """Inspect Part 7.1 offline TTS providers, dependencies, SAPI voices, and privacy posture."""
    cfg = context.config_manager.get_config()
    paths = context.config_manager.get_paths()
    diag = collect_tts_diagnostics(config=cfg, project_root=paths.project_root, deep_hash_verify=False)
    sapi = diag["sapi"]
    msg = (
        f"Voice TTS: enabled={diag['enabled']} | status={diag['overall_status']} | "
        f"mode={diag['configured_provider_mode']} | kokoro_verified={diag['verification']['verified']} | "
        f"sapi_voices={sapi['voice_count']} (hindi_sapi={sapi['hindi_voice_installed']})"
    )
    return CommandResult(
        request_id=context.request.request_id,
        command_id="voice.tts_status",
        status=CommandResultStatus.SUCCESS,
        message=msg,
        data=diag,
    )


def handle_voice_list_voices(context: CommandContext, _parsed: ParsedCommand) -> CommandResult:
    """List reviewed Kokoro presets and installed desktop SAPI voices (read-only)."""
    svc = _get_or_create_tts_service(context)
    presets = [p.to_dict() for p in svc.presets.list_presets()]
    diag = svc.get_status()
    sapi_voices = diag["sapi"]["voices"]
    lines = [
        f"  - Preset {p['preset_id']}: voice={p['voice_id']} ({p['language']}, provider={p['provider_id']})"
        for p in presets
    ]
    lines.extend(
        f"  - SAPI Desktop: {v['description']} (lcid={v['language_lcid']}, hi={v['is_hindi']})"
        for v in sapi_voices
    )
    return CommandResult(
        request_id=context.request.request_id,
        command_id="voice.list_voices",
        status=CommandResultStatus.SUCCESS,
        message="Available Voice Presets & SAPI Voices:\n" + "\n".join(lines),
        data={"presets": presets, "sapi_voices": sapi_voices},
    )


def handle_voice_test_en(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    """Test offline English speech synthesis (plays audio only when --play flag is provided)."""
    play = "--play" in set(parsed.flags)
    svc = _get_or_create_tts_service(context)
    res = svc.speak_text(
        "Good morning, sir. JARVIS offline voice check is ready.",
        language="en-gb",
        play=play,
        cancel_token=context.cancellation_token,
    )
    st = (
        CommandResultStatus.SUCCESS
        if res.status.value in {"SYNTHESIZED", "PLAYBACK_COMPLETED"}
        else (CommandResultStatus.NOT_AVAILABLE if res.error_code == "TTS_DISABLED" else CommandResultStatus.FAILED)
    )
    return CommandResult(
        request_id=context.request.request_id,
        command_id="voice.test_en_voice",
        status=st,
        message=res.message,
        data=res.to_safe_dict(),
        error_code=res.error_code,
    )


def handle_voice_test_hi(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    """Test offline Hindi speech synthesis (refuses English voice impersonation cleanly)."""
    play = "--play" in set(parsed.flags)
    svc = _get_or_create_tts_service(context)
    res = svc.speak_text(
        "नमस्ते सर। क्रोम तैयार है।",
        language="hi-in",
        play=play,
        cancel_token=context.cancellation_token,
    )
    st = (
        CommandResultStatus.SUCCESS
        if res.status.value in {"SYNTHESIZED", "PLAYBACK_COMPLETED"}
        else (CommandResultStatus.NOT_AVAILABLE if res.error_code == "TTS_DISABLED" else CommandResultStatus.FAILED)
    )
    return CommandResult(
        request_id=context.request.request_id,
        command_id="voice.test_hi_voice",
        status=st,
        message=res.message,
        data=res.to_safe_dict(),
        error_code=res.error_code,
    )


def handle_voice_stop_speaking(context: CommandContext, _parsed: ParsedCommand) -> CommandResult:
    """Immediately stop any JARVIS-owned TTS synthesis, queue, or audio playback."""
    svc = context.services.get("voice_tts")
    if isinstance(svc, SpeechSynthesisService):
        rep = svc.stop_speaking(reason="user_stop_command")
        return CommandResult(
            request_id=context.request.request_id,
            command_id="voice.stop_speaking",
            status=CommandResultStatus.SUCCESS,
            message=f"Speech stopped cleanly (outcome={rep.get('outcome')}, cancelled_jobs={rep.get('cancelled_jobs')}).",
            data=rep,
        )
    return CommandResult(
        request_id=context.request.request_id,
        command_id="voice.stop_speaking",
        status=CommandResultStatus.SUCCESS,
        message="Speech synthesis/playback stopped cleanly (active_cancelled=False).",
        data={"cancelled": False},
    )


def _get_or_create_response_service(context: CommandContext) -> Any:
    from jarvis_lite.responses import ResponseService

    cfg = context.config_manager.get_config()
    paths = context.config_manager.get_paths()
    existing = context.services.get("response_service")
    if isinstance(existing, ResponseService) and existing._config == cfg:  # noqa: SLF001
        return existing
    svc = ResponseService(config=cfg, project_root=paths.project_root)
    context.services["response_service"] = svc
    return svc


def _apply_trusted_runtime_override(context: CommandContext, override: dict[str, Any]) -> Any:
    from copy import deepcopy

    from jarvis_lite.config.loader import deep_merge

    if context.request.input_source == InputSource.INTERNAL_WORKFLOW:
        raise ValueError("Untrusted workflow source cannot mutate personality preferences.")
    prev = deepcopy(getattr(context.config_manager, "_last_overrides", {}) or {})
    merged = deep_merge(prev, override)
    snap = context.config_manager.load(runtime_overrides=merged)
    # Refresh cached TTS/response services cleanly so new preferences take effect immediately
    old_resp = context.services.get("response_service")
    if old_resp is not None and hasattr(old_resp, "bump_generation"):
        old_resp.bump_generation()
    context.services.pop("response_service", None)
    context.services.pop("voice_tts", None)
    return snap.config


def handle_voice_personality_status(context: CommandContext, _parsed: ParsedCommand) -> CommandResult:
    """Inspect Part 7.3 active personality, addressing, verbosity, speed, and template validation."""
    svc = _get_or_create_response_service(context)
    cfg = context.config_manager.get_config()
    p = cfg.personality
    t = cfg.voice.tts
    data = {
        "enabled": p.enabled,
        "assistant_name": p.assistant_name,
        "preset": p.preset,
        "language": p.language,
        "addressing_style": p.addressing_style,
        "verbosity": p.verbosity,
        "speech_speed": t.speed,
        "english_voice_preset": t.english_preset,
        "hindi_voice_preset": t.hindi_preset,
        "template_count": len(svc.templates.templates),
        "template_revisions": svc.templates.revisions,
    }
    return CommandResult(
        request_id=context.request.request_id,
        command_id="voice.personality_status",
        status=CommandResultStatus.SUCCESS,
        message=(
            f"Personality: {p.preset} | language={p.language} | addressing={p.addressing_style} | "
            f"verbosity={p.verbosity} | speed={t.speed} | templates={len(svc.templates.templates)}"
        ),
        data=data,
    )


def handle_voice_list_personalities(context: CommandContext, _parsed: ParsedCommand) -> CommandResult:
    """List available reviewed personality presets."""
    svc = _get_or_create_response_service(context)
    presets = [p.to_dict() for p in svc.personalities.list_presets()]
    lines = [f"  - {p['preset_id']}: {p['display_name']} ({p['formality']})" for p in presets]
    return CommandResult(
        request_id=context.request.request_id,
        command_id="voice.list_personalities",
        status=CommandResultStatus.SUCCESS,
        message="Available Personality Presets:\n" + "\n".join(lines),
        data={"presets": presets},
    )


def handle_voice_set_personality(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    """Switch active personality preset safely via ConfigurationManager validation."""
    raw = " ".join(parsed.positional_args).strip().lower()
    aliases = {"classic": "classic_jarvis"}
    target = aliases.get(raw, raw)
    svc = _get_or_create_response_service(context)
    try:
        preset = svc.personalities.get(target)
        cfg = _apply_trusted_runtime_override(context, {"personality": {"preset": preset.preset_id}})
    except Exception as exc:  # noqa: BLE001
        return CommandResult(
            request_id=context.request.request_id,
            command_id="voice.set_personality",
            status=CommandResultStatus.INVALID_INPUT,
            message=f"Could not set personality '{raw}': {exc}",
            error_code="INVALID_PERSONALITY",
        )
    return CommandResult(
        request_id=context.request.request_id,
        command_id="voice.set_personality",
        status=CommandResultStatus.SUCCESS,
        message=f"Personality updated to '{cfg.personality.preset}'.",
        data={"preset": cfg.personality.preset},
    )


def handle_voice_set_response_language(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    """Switch preferred response language (en, hi, or hinglish)."""
    raw = " ".join(parsed.positional_args).strip().lower()
    lang_map = {"english": "en", "en": "en", "hindi": "hi", "hi": "hi", "hinglish": "hinglish"}
    target = lang_map.get(raw)
    if not target:
        return CommandResult(
            request_id=context.request.request_id,
            command_id="voice.set_response_language",
            status=CommandResultStatus.INVALID_INPUT,
            message="Unsupported response language. Choose English, Hindi, or Hinglish.",
            error_code="INVALID_LANGUAGE",
        )
    cfg = _apply_trusted_runtime_override(context, {"personality": {"language": target}})
    return CommandResult(
        request_id=context.request.request_id,
        command_id="voice.set_response_language",
        status=CommandResultStatus.SUCCESS,
        message=f"Response language updated to '{cfg.personality.language}'.",
        data={"language": cfg.personality.language},
    )


def handle_voice_set_addressing(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    """Switch addressing style (sir, maam, none, name, or custom)."""
    raw = " ".join(parsed.positional_args).strip().lower()
    style_map = {"sir": "sir", "maam": "maam", "ma'am": "maam", "none": "none", "name": "name", "custom": "custom"}
    target = style_map.get(raw)
    if not target:
        return CommandResult(
            request_id=context.request.request_id,
            command_id="voice.set_addressing",
            status=CommandResultStatus.INVALID_INPUT,
            message="Unsupported addressing style. Use sir, maam, none, name, or custom.",
            error_code="INVALID_ADDRESSING",
        )
    cfg = _apply_trusted_runtime_override(context, {"personality": {"addressing_style": target}})
    return CommandResult(
        request_id=context.request.request_id,
        command_id="voice.set_addressing",
        status=CommandResultStatus.SUCCESS,
        message=f"Addressing style updated to '{cfg.personality.addressing_style}'.",
        data={"addressing_style": cfg.personality.addressing_style},
    )


def handle_voice_set_speech_speed(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    """Update effective TTS speed multiplier cleanly (0.5..2.0 or named preset)."""
    from jarvis_lite.responses import resolve_speech_speed

    raw = " ".join(parsed.positional_args).strip()
    try:
        speed = resolve_speech_speed(raw)
        cfg = _apply_trusted_runtime_override(context, {"voice": {"tts": {"speed": speed}}})
    except Exception as exc:  # noqa: BLE001
        return CommandResult(
            request_id=context.request.request_id,
            command_id="voice.set_speech_speed",
            status=CommandResultStatus.INVALID_INPUT,
            message=f"Invalid speech speed '{raw}': {exc}",
            error_code="INVALID_SPEECH_SPEED",
        )
    return CommandResult(
        request_id=context.request.request_id,
        command_id="voice.set_speech_speed",
        status=CommandResultStatus.SUCCESS,
        message=f"Speech speed updated to {cfg.voice.tts.speed:.2f}x.",
        data={"speed": cfg.voice.tts.speed},
    )


def handle_voice_test_current_voice(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    """Render a greeting in current personality & synthesize/play via active TTS preset."""
    play = "--play" in set(parsed.flags)
    resp_svc = _get_or_create_response_service(context)
    tts_svc = _get_or_create_tts_service(context)
    msg = resp_svc.render_greeting()
    res = resp_svc.speak_response(msg, tts_service=tts_svc, play=play, cancel_token=context.cancellation_token)
    st = (
        CommandResultStatus.SUCCESS
        if res.status.value in {"SYNTHESIZED", "PLAYBACK_COMPLETED"}
        else (CommandResultStatus.NOT_AVAILABLE if res.error_code == "TTS_DISABLED" else CommandResultStatus.FAILED)
    )
    return CommandResult(
        request_id=context.request.request_id,
        command_id="voice.test_current_voice",
        status=st,
        message=f"{msg.display_text} | {res.message}",
        data={"response": msg.to_safe_dict(), "synthesis": res.to_safe_dict()},
        error_code=res.error_code,
    )


def handle_voice_speech_queue_status(context: CommandContext, _parsed: ParsedCommand) -> CommandResult:
    """Inspect Part 7.4 in-session speech scheduler & coordination state (read-only)."""
    svc = _get_or_create_tts_service(context)
    st = svc.scheduler.get_status()
    return CommandResult(
        request_id=context.request.request_id,
        command_id="voice.speech_queue_status",
        status=CommandResultStatus.SUCCESS,
        message=(
            f"Speech Queue: synth={st['synthesis_state']}, play={st['playback_state']}, "
            f"pending={st['pending_jobs']}, ready={st['ready_chunks']} ({st['ready_audio_bytes']} bytes)"
        ),
        data=st,
    )


def handle_voice_clear_pending_speech(context: CommandContext, _parsed: ParsedCommand) -> CommandResult:
    """Clear pending queued speech jobs in this session cleanly."""
    svc = _get_or_create_tts_service(context)
    cleared = svc.scheduler.clear_pending()
    return CommandResult(
        request_id=context.request.request_id,
        command_id="voice.clear_pending_speech",
        status=CommandResultStatus.SUCCESS,
        message=f"Cleared {cleared} pending speech job(s).",
        data={"cleared": cleared},
    )


def handle_voice_cache_status(context: CommandContext, _parsed: ParsedCommand) -> CommandResult:
    """Inspect Part 7.4 bounded static-phrase cache metrics & policy (read-only)."""
    svc = _get_or_create_tts_service(context)
    stats = svc.cache.stats().to_dict()
    return CommandResult(
        request_id=context.request.request_id,
        command_id="voice.cache_status",
        status=CommandResultStatus.SUCCESS,
        message=(
            f"Voice Cache: mem={stats['memory_entries']}/{stats['memory_max_entries']} ({stats['memory_bytes']} bytes), "
            f"disk_enabled={stats['disk_enabled']}, hits={stats['hits']}, misses={stats['misses']}"
        ),
        data=stats,
    )
