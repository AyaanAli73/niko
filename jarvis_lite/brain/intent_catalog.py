"""Canonical stable intent catalog validated against the unified ToolRegistry."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

from jarvis_lite.tools.registry import ToolRegistry


@dataclass(frozen=True)
class IntentDefinition:
    """Stable semantic intent identifier mapped to an existing tool or shell command."""

    intent_id: str
    category: str
    description: str
    target_tool_id: str | None = None
    existing_command_id: str | None = None
    required_slots: tuple[str, ...] = ()
    optional_slots: tuple[str, ...] = ()
    supports_dry_run: bool = True

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class IntentCatalog:
    """Trusted registry of semantic intents validated against ToolRegistry tool IDs."""

    def __init__(self, tool_registry: ToolRegistry) -> None:
        self._tool_registry = tool_registry
        self._intents: dict[str, IntentDefinition] = {}
        self._register_builtin_intents()

    def register(self, definition: IntentDefinition) -> None:
        if definition.intent_id in self._intents:
            raise ValueError(f"Duplicate intent_id '{definition.intent_id}'.")
        if definition.target_tool_id is not None and not self._tool_registry.contains(definition.target_tool_id):
            raise ValueError(
                f"Intent '{definition.intent_id}' references unknown tool_id '{definition.target_tool_id}'."
            )
        self._intents[definition.intent_id] = definition

    def get(self, intent_id: str) -> IntentDefinition | None:
        return self._intents.get(intent_id)

    def contains(self, intent_id: str) -> bool:
        return intent_id in self._intents

    def list_intents(self) -> list[IntentDefinition]:
        return sorted(self._intents.values(), key=lambda i: i.intent_id)

    def _register_builtin_intents(self) -> None:
        defs = (
            # Assistant / Session / Diagnostics
            IntentDefinition("assistant.stop", "AUTOMATION_CONTROL", "Emergency stop active automation.", target_tool_id="automation.stop"),
            IntentDefinition("assistant.greet", "GENERAL", "Greet user.", existing_command_id="general.greet"),
            IntentDefinition("assistant.help", "GENERAL", "Display command help.", existing_command_id="general.help"),
            IntentDefinition("assistant.about", "GENERAL", "Display application info.", existing_command_id="general.about"),
            IntentDefinition("assistant.version", "GENERAL", "Display version.", existing_command_id="general.version"),
            IntentDefinition("assistant.capabilities", "GENERAL", "List supported capabilities.", existing_command_id="general.capabilities"),
            IntentDefinition("assistant.status", "SYSTEM_INFORMATION", "Show system status.", existing_command_id="system.status"),
            IntentDefinition("system.cpu", "SYSTEM_INFORMATION", "Show CPU usage.", target_tool_id="system.cpu"),
            IntentDefinition("system.memory", "SYSTEM_INFORMATION", "Show RAM usage.", target_tool_id="system.memory"),
            IntentDefinition("system.storage", "SYSTEM_INFORMATION", "Show storage usage.", target_tool_id="system.storage"),
            IntentDefinition("system.resources", "SYSTEM_INFORMATION", "Show resource usage.", target_tool_id="system.resources"),
            IntentDefinition("system.battery", "SYSTEM_INFORMATION", "Show battery status.", target_tool_id="battery.status"),
            IntentDefinition("diagnostics.doctor", "DIAGNOSTICS", "Run JARVIS doctor check.", target_tool_id="diagnostics.doctor"),
            IntentDefinition("diagnostics.config", "CONFIGURATION", "Show configuration summary.", existing_command_id="config.summary"),
            IntentDefinition("session.status", "SESSION", "Show session info.", existing_command_id="session.info"),
            IntentDefinition("session.clear", "SESSION", "Clear terminal screen.", existing_command_id="session.clear"),
            IntentDefinition("session.exit", "SESSION", "Exit interactive shell.", existing_command_id="session.exit"),
            IntentDefinition("power.shutdown", "POWER", "Restricted shutdown operation.", target_tool_id="power.shutdown"),
            IntentDefinition("power.restart", "POWER", "Restricted restart operation.", target_tool_id="power.restart"),
            IntentDefinition("power.sleep", "POWER", "Restricted sleep operation.", target_tool_id="power.sleep"),
            IntentDefinition("power.lock", "POWER", "Restricted lock operation.", target_tool_id="power.lock"),
            # Applications
            IntentDefinition("application.open", "APPLICATION", "Open approved Windows application.", target_tool_id="apps.open", required_slots=("alias",)),
            IntentDefinition("application.status", "APPLICATION", "Check running/installed application status.", target_tool_id="apps.status", required_slots=("alias",)),
            IntentDefinition("application.info", "APPLICATION", "Inspect registered application metadata.", target_tool_id="apps.info", required_slots=("alias",)),
            IntentDefinition("application.list", "APPLICATION", "List supported or installed applications.", target_tool_id="apps.list"),
            # Windows
            IntentDefinition("window.focus", "WINDOW", "Bring application window to foreground.", target_tool_id="windows.focus", required_slots=("window_id",)),
            IntentDefinition("window.minimize", "WINDOW", "Minimize application window.", target_tool_id="windows.minimize", required_slots=("window_id",)),
            IntentDefinition("window.maximize", "WINDOW", "Maximize application window.", target_tool_id="windows.maximize", required_slots=("window_id",)),
            IntentDefinition("window.restore", "WINDOW", "Restore application window.", target_tool_id="windows.restore", required_slots=("window_id",)),
            IntentDefinition("window.close", "WINDOW", "Gracefully close application window.", target_tool_id="windows.close", required_slots=("window_id",)),
            IntentDefinition("window.list", "WINDOW", "List visible application windows.", target_tool_id="windows.list"),
            IntentDefinition("window.active", "WINDOW", "Inspect active foreground window.", target_tool_id="windows.active"),
            IntentDefinition("window.place", "WINDOW", "Snap window to screen region.", target_tool_id="windows.place", required_slots=("window_id", "preset")),
            IntentDefinition("window.move_to_monitor", "WINDOW", "Move window to target monitor.", target_tool_id="windows.move_to_monitor", required_slots=("window_id", "monitor")),
            IntentDefinition("window.move", "WINDOW", "Move window to coordinates.", target_tool_id="windows.move", required_slots=("window_id", "x", "y")),
            IntentDefinition("window.resize", "WINDOW", "Resize application window.", target_tool_id="windows.resize", required_slots=("window_id", "width", "height")),
            # Audio & Display
            IntentDefinition("audio.volume.set", "AUDIO", "Set system master volume percent (0..100).", target_tool_id="audio.set_volume", required_slots=("percent",)),
            IntentDefinition("audio.volume.increase", "AUDIO", "Increase system master volume.", target_tool_id="audio.increase_volume"),
            IntentDefinition("audio.volume.decrease", "AUDIO", "Decrease system master volume.", target_tool_id="audio.decrease_volume"),
            IntentDefinition("audio.volume.get", "AUDIO", "Read current system volume.", target_tool_id="audio.get_volume"),
            IntentDefinition("audio.mute", "AUDIO", "Mute system audio.", target_tool_id="audio.mute"),
            IntentDefinition("audio.unmute", "AUDIO", "Unmute system audio.", target_tool_id="audio.unmute"),
            IntentDefinition("audio.mute.get", "AUDIO", "Read system mute status.", target_tool_id="audio.get_mute"),
            IntentDefinition("display.brightness.set", "DISPLAY", "Set display brightness percent.", target_tool_id="display.set_brightness", required_slots=("percent",)),
            IntentDefinition("display.brightness.get", "DISPLAY", "Read current display brightness.", target_tool_id="display.get_brightness"),
            # Browser / Search / Media / Tabs
            IntentDefinition("browser.launch", "BROWSER", "Launch managed automation browser.", target_tool_id="browser.launch"),
            IntentDefinition("browser.close", "BROWSER", "Close managed browser session.", target_tool_id="browser.close"),
            IntentDefinition("browser.status", "BROWSER", "Inspect browser session status.", target_tool_id="browser.status"),
            IntentDefinition("browser.navigate", "BROWSER", "Navigate managed browser to URL.", target_tool_id="browser.navigate", required_slots=("url",)),
            IntentDefinition("browser.open_url", "BROWSER", "Open safe URL or website alias.", target_tool_id="browser.open_url", required_slots=("target",)),
            IntentDefinition("browser.search.google", "BROWSER", "Search Google preserving literal query.", target_tool_id="browser.search_google", required_slots=("query",)),
            IntentDefinition("browser.search.youtube", "BROWSER", "Search YouTube preserving literal query.", target_tool_id="browser.search_youtube", required_slots=("query",)),
            IntentDefinition("browser.search.repeat", "BROWSER", "Repeat last browser search.", target_tool_id="browser.repeat_search"),
            IntentDefinition("browser.search.status", "BROWSER", "Show last search status.", target_tool_id="browser.search_status"),
            IntentDefinition("browser.media.play_result", "BROWSER", "Play or open nth video result from verified snapshot.", target_tool_id="browser.play_result"),
            IntentDefinition("browser.result.open", "BROWSER", "Open nth search result from verified snapshot.", target_tool_id="browser.open_video_result"),
            IntentDefinition("browser.media.play", "BROWSER", "Play HTML5 video in active browser tab.", target_tool_id="browser.media_play"),
            IntentDefinition("browser.media.pause", "BROWSER", "Pause HTML5 video in active browser tab.", target_tool_id="browser.media_pause"),
            IntentDefinition("browser.media.resume", "BROWSER", "Resume HTML5 video in active browser tab.", target_tool_id="browser.media_resume"),
            IntentDefinition("browser.media.fullscreen", "BROWSER", "Enter fullscreen on active browser media.", target_tool_id="browser.media_enter_fullscreen"),
            IntentDefinition("browser.media.exit_fullscreen", "BROWSER", "Exit fullscreen on active browser media.", target_tool_id="browser.media_exit_fullscreen"),
            IntentDefinition("browser.media.status", "BROWSER", "Inspect HTML5 player status.", target_tool_id="browser.media_status"),
            IntentDefinition("browser.tab.new", "BROWSER", "Open new browser tab.", target_tool_id="browser.tabs_new"),
            IntentDefinition("browser.tab.list", "BROWSER", "List open browser tabs.", target_tool_id="browser.tabs_list"),
            IntentDefinition("browser.tab.select", "BROWSER", "Select browser tab by index or title.", target_tool_id="browser.tabs_select"),
            IntentDefinition("browser.tab.next", "BROWSER", "Switch to next browser tab.", target_tool_id="browser.tabs_next"),
            IntentDefinition("browser.tab.previous", "BROWSER", "Switch to previous browser tab.", target_tool_id="browser.tabs_previous"),
            IntentDefinition("browser.tab.close", "BROWSER", "Close browser tab cleanly.", target_tool_id="browser.tabs_close"),
            IntentDefinition("browser.back", "BROWSER", "Navigate back in browser history.", target_tool_id="browser.back"),
            IntentDefinition("browser.forward", "BROWSER", "Navigate forward in browser history.", target_tool_id="browser.forward"),
            IntentDefinition("browser.reload", "BROWSER", "Reload current browser tab.", target_tool_id="browser.reload"),
            IntentDefinition("network.status", "DIAGNOSTICS", "Check local network adapter availability.", target_tool_id="network.status"),
            IntentDefinition("network.diagnose", "DIAGNOSTICS", "Authorized external network connectivity check.", target_tool_id="network.diagnose"),
            # Filesystem Search & Mutations & Text Editing
            IntentDefinition("filesystem.search", "FILES", "Scoped local file search inside approved roots.", target_tool_id="files.find"),
            IntentDefinition("filesystem.find_latest", "FILES", "Find latest files inside approved roots.", target_tool_id="files.find_latest"),
            IntentDefinition("filesystem.list_roots", "FILES", "List configured approved search roots.", target_tool_id="files.list_roots"),
            IntentDefinition("filesystem.list_directory", "FILES", "List immediate entries in an approved folder.", target_tool_id="files.list_directory", required_slots=("root",)),
            IntentDefinition("filesystem.metadata", "FILES", "Get file metadata.", target_tool_id="files.get_metadata"),
            IntentDefinition("filesystem.create_folder", "FILES", "Create new folder in approved root.", target_tool_id="files.create_folder"),
            IntentDefinition("filesystem.create_file", "FILES", "Create empty text file in approved root.", target_tool_id="files.create_file"),
            IntentDefinition("filesystem.rename", "FILES", "Rename file safely without overwriting.", target_tool_id="files.rename_file", required_slots=("new_name",)),
            IntentDefinition("filesystem.rename_folder", "FILES", "Rename folder safely without overwriting.", target_tool_id="files.rename_folder", required_slots=("new_name",)),
            IntentDefinition("filesystem.text.read", "FILES", "Read plain-text file content safely.", target_tool_id="files.read_text"),
            IntentDefinition("filesystem.text.create", "FILES", "Create plain-text file with content.", target_tool_id="files.create_text", required_slots=("root", "name", "text")),
            IntentDefinition("filesystem.text.initialize", "FILES", "Write initial text to empty file.", target_tool_id="files.initialize_text", required_slots=("text",)),
            IntentDefinition("filesystem.text.append", "FILES", "Append literal text with backup protection.", target_tool_id="files.append_text", required_slots=("text",)),
            IntentDefinition("filesystem.text.replace_text", "FILES", "Replace literal substring with backup.", target_tool_id="files.replace_text", required_slots=("old_text", "new_text")),
            IntentDefinition("filesystem.text.replace_content", "FILES", "Replace full file text with backup & confirmation.", target_tool_id="files.replace_content", required_slots=("text",)),
            # GUI Typing / Keyboard / Mouse
            IntentDefinition("desktop.text.type", "TEXT", "Type verified Unicode literal text into approved app.", target_tool_id="text.type", required_slots=("target", "text")),
            IntentDefinition("keyboard.press", "KEYBOARD", "Press keyboard key in target window.", target_tool_id="keyboard.press", required_slots=("key", "target")),
            IntentDefinition("keyboard.shortcut", "KEYBOARD", "Execute keyboard shortcut in target window.", target_tool_id="keyboard.shortcut", required_slots=("shortcut", "target")),
            IntentDefinition("mouse.position", "MOUSE", "Read current desktop cursor coordinates.", target_tool_id="mouse.position"),
            IntentDefinition("mouse.scroll", "MOUSE", "Scroll inside target window.", target_tool_id="mouse.scroll"),
            # Documents & PDF
            IntentDefinition("document.open", "DOCUMENTS", "Open local document via registered viewer.", target_tool_id="documents.open"),
            IntentDefinition("document.metadata", "DOCUMENTS", "Inspect document file metadata.", target_tool_id="documents.get_metadata"),
            IntentDefinition("document.page_count", "DOCUMENTS", "Count PDF pages in isolated worker.", target_tool_id="documents.pdf_page_count"),
            IntentDefinition("document.extract", "DOCUMENTS", "Extract PDF page text in isolated worker.", target_tool_id="documents.pdf_extract_text"),
            IntentDefinition("document.search", "DOCUMENTS", "Search text inside local PDF in isolated worker.", target_tool_id="documents.pdf_search", required_slots=("query",)),
            IntentDefinition("document.status", "DOCUMENTS", "Show active document context status.", target_tool_id="documents.status"),
            # Workflows
            IntentDefinition("workflow.list", "WORKFLOWS", "List registered desktop workflows.", target_tool_id="workflows.list"),
            IntentDefinition("workflow.inspect", "WORKFLOWS", "Inspect workflow definition.", target_tool_id="workflows.inspect", required_slots=("workflow_id",)),
            IntentDefinition("workflow.preview", "WORKFLOWS", "Preview workflow plan without side effects.", target_tool_id="workflows.preview", required_slots=("workflow_id",)),
            IntentDefinition("workflow.run", "WORKFLOWS", "Execute reviewed declarative workflow.", target_tool_id="workflows.run", required_slots=("workflow_id",)),
            IntentDefinition("workflow.status", "WORKFLOWS", "Inspect active or recent workflow run.", target_tool_id="workflows.status"),
            IntentDefinition("workflow.history", "WORKFLOWS", "List session-local workflow receipts.", target_tool_id="workflows.history"),
            IntentDefinition("workflow.resume", "WORKFLOWS", "Resume waiting/confirmed workflow run.", target_tool_id="workflows.resume"),
            IntentDefinition("workflow.preview_undo", "WORKFLOWS", "Inspect eligible workflow undo steps.", target_tool_id="workflows.preview_undo"),
            IntentDefinition("workflow.undo", "WORKFLOWS", "Execute confirmed eligible undo restore.", target_tool_id="workflows.execute_undo", required_slots=("undo_id",)),
            # Local AI Lifecycle (Phase 05 Part 5.2)
            IntentDefinition("ai.model_status", "DIAGNOSTICS", "Inspect local AI model status without loading.", existing_command_id="model.status"),
            IntentDefinition("ai.model_load", "CONFIGURATION", "Load local AI model runtime on demand.", existing_command_id="model.load"),
            IntentDefinition("ai.model_unload", "CONFIGURATION", "Unload local AI model runtime cleanly.", existing_command_id="model.unload"),
            IntentDefinition("ai.model_test", "DIAGNOSTICS", "Test bounded preview-only local AI inference.", existing_command_id="model.test"),
            IntentDefinition("ai.planner_status", "DIAGNOSTICS", "Inspect structured AI planner status cleanly.", existing_command_id="planner.status"),
            IntentDefinition("ai.planner_pending", "DIAGNOSTICS", "List pending AI proposals.", existing_command_id="planner.pending"),
            IntentDefinition("ai.planner_confirm", "CONFIGURATION", "Confirm pending AI proposal execution.", existing_command_id="planner.confirm"),
            IntentDefinition("ai.planner_cancel", "CONFIGURATION", "Cancel pending AI proposal.", existing_command_id="planner.cancel"),
            # Offline Voice Capture Foundation (Phase 06 Part 6.1)
            IntentDefinition("voice.list_mics", "VOICE_CAPTURE", "List selectable host microphones (read-only).", existing_command_id="voice.list_mics"),
            IntentDefinition("voice.status", "VOICE_CAPTURE", "Inspect voice capture status and privacy posture.", existing_command_id="voice.status"),
            IntentDefinition("voice.select_mic", "VOICE_CAPTURE", "Select a specific microphone for session use.", existing_command_id="voice.select_mic", required_slots=("target",)),
            IntentDefinition("voice.use_default_mic", "VOICE_CAPTURE", "Revert to system default microphone.", existing_command_id="voice.use_default_mic"),
            IntentDefinition("voice.test_mic", "VOICE_CAPTURE", "Run explicit bounded microphone signal test.", existing_command_id="voice.test_mic"),
            IntentDefinition("voice.cancel_recording", "VOICE_CAPTURE", "Cancel active microphone capture immediately.", existing_command_id="voice.cancel_recording"),
            IntentDefinition("voice.discard_recording", "VOICE_CAPTURE", "Discard temporary captured PCM audio from memory.", existing_command_id="voice.discard_recording"),
            IntentDefinition("voice.vad_status", "VOICE_CAPTURE", "Inspect Part 6.2 VAD thresholds and noise estimate.", existing_command_id="voice.vad_status"),
            IntentDefinition("voice.calibrate_noise", "VOICE_CAPTURE", "Run bounded quiet-room ambient noise calibration.", existing_command_id="voice.calibrate_noise"),
            IntentDefinition("voice.stt_status", "VOICE_CAPTURE", "Inspect Part 6.3 offline STT status and assets.", existing_command_id="voice.stt_status"),
            IntentDefinition("voice.transcribe", "VOICE_CAPTURE", "Transcribe session audio offline (preview-only).", existing_command_id="voice.transcribe"),
            IntentDefinition("voice.normalizer_status", "VOICE_CAPTURE", "Inspect Part 6.4 Hindi/Hinglish normalizer status.", existing_command_id="voice.normalizer_status"),
            IntentDefinition("voice.routing_status", "VOICE_CAPTURE", "Inspect Part 6.4 voice routing & confirmation posture.", existing_command_id="voice.routing_status"),
            IntentDefinition("voice.provider_status", "VOICE_CAPTURE", "Inspect Part 6.5 Whisper/Vosk provider readiness.", existing_command_id="voice.provider_status"),
            IntentDefinition("voice.select_provider", "VOICE_CAPTURE", "Explicitly switch active speech provider.", existing_command_id="voice.select_provider", required_slots=("provider",)),
            IntentDefinition("voice.wake_status", "VOICE_CAPTURE", "Inspect Part 6.5 wake-word status and privacy posture.", existing_command_id="voice.wake_status"),
            IntentDefinition("voice.enable_wake", "VOICE_CAPTURE", "Explicitly enable Hey Jarvis wake listening.", existing_command_id="voice.enable_wake"),
            IntentDefinition("voice.disable_wake", "VOICE_CAPTURE", "Disable wake listening cleanly.", existing_command_id="voice.disable_wake"),
            IntentDefinition("voice.tts_status", "VOICE_CAPTURE", "Inspect Part 7.1 offline TTS status.", existing_command_id="voice.tts_status"),
            IntentDefinition("voice.list_voices", "VOICE_CAPTURE", "List reviewed voice presets & installed SAPI voices.", existing_command_id="voice.list_voices"),
            IntentDefinition("voice.test_en_voice", "VOICE_CAPTURE", "Test English offline voice synthesis.", existing_command_id="voice.test_en_voice"),
            IntentDefinition("voice.test_hi_voice", "VOICE_CAPTURE", "Test Hindi offline voice synthesis.", existing_command_id="voice.test_hi_voice"),
            IntentDefinition("voice.stop_speaking", "VOICE_CAPTURE", "Stop active speech synthesis & playback.", existing_command_id="voice.stop_speaking"),
            IntentDefinition("voice.personality_status", "VOICE_CAPTURE", "Inspect Part 7.3 active personality settings.", existing_command_id="voice.personality_status"),
            IntentDefinition("voice.list_personalities", "VOICE_CAPTURE", "List built-in JARVIS personality presets.", existing_command_id="voice.list_personalities"),
            IntentDefinition("voice.set_personality", "VOICE_CAPTURE", "Set active personality preset.", existing_command_id="voice.set_personality"),
            IntentDefinition("voice.set_response_language", "VOICE_CAPTURE", "Set active response language.", existing_command_id="voice.set_response_language"),
            IntentDefinition("voice.set_addressing", "VOICE_CAPTURE", "Set active addressing style.", existing_command_id="voice.set_addressing"),
            IntentDefinition("voice.set_speech_speed", "VOICE_CAPTURE", "Set active speech speed.", existing_command_id="voice.set_speech_speed"),
            IntentDefinition("voice.test_current_voice", "VOICE_CAPTURE", "Test current personality & voice preset.", existing_command_id="voice.test_current_voice"),
            IntentDefinition("voice.speech_queue_status", "VOICE_CAPTURE", "Inspect Part 7.4 async speech queue status.", existing_command_id="voice.speech_queue_status"),
            IntentDefinition("voice.clear_pending_speech", "VOICE_CAPTURE", "Clear pending queued speech jobs.", existing_command_id="voice.clear_pending_speech"),
            IntentDefinition("voice.cache_status", "VOICE_CAPTURE", "Inspect Part 7.4 voice cache metrics.", existing_command_id="voice.cache_status"),
        )
        for d in defs:
            self.register(d)
