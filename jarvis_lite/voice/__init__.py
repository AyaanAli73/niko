"""JARVIS Lite Phase 06 Part 6.1 offline voice capture and signal foundation."""

from jarvis_lite.voice.audio_buffer import BoundedAudioBuffer
from jarvis_lite.voice.audio_format import negotiate_capture_format, validate_pcm_format
from jarvis_lite.voice.backend import AudioBackend, FakeAudioBackend, RawAudioDeviceRecord
from jarvis_lite.voice.capture import VoiceCaptureManager
from jarvis_lite.voice.device_selection import revalidate_selected_device, select_input_device
from jarvis_lite.voice.devices import enumerate_input_devices
from jarvis_lite.voice.diagnostics import collect_voice_capture_diagnostics
from jarvis_lite.voice.errors import VOICE_ERROR_CODES, VoiceCaptureError
from jarvis_lite.voice.models import (
    TARGET_CAPTURE_FORMAT,
    AudioDeviceInfo,
    AudioFormat,
    AudioSignalMetrics,
    CaptureLifecycleState,
    CaptureRequest,
    CaptureResult,
    CaptureSessionInfo,
    DeviceSelectionResult,
    RecordingIndicatorSnapshot,
)
from jarvis_lite.voice.push_to_talk import PushToTalkController
from jarvis_lite.voice.resampler import (
    downmix_to_mono_int16,
    normalize_pcm_to_target,
    resample_mono_int16,
)
from jarvis_lite.voice.signal_metrics import compute_signal_metrics
from jarvis_lite.voice.sounddevice_backend import SoundDeviceAudioBackend
from jarvis_lite.voice.wav_export import export_capture_wav

__all__ = [
    "AudioBackend",
    "AudioDeviceInfo",
    "AudioFormat",
    "AudioSignalMetrics",
    "BoundedAudioBuffer",
    "CaptureLifecycleState",
    "CaptureRequest",
    "CaptureResult",
    "CaptureSessionInfo",
    "DeviceSelectionResult",
    "FakeAudioBackend",
    "PushToTalkController",
    "RawAudioDeviceRecord",
    "RecordingIndicatorSnapshot",
    "SoundDeviceAudioBackend",
    "TARGET_CAPTURE_FORMAT",
    "VOICE_ERROR_CODES",
    "VoiceCaptureError",
    "VoiceCaptureManager",
    "collect_voice_capture_diagnostics",
    "compute_signal_metrics",
    "downmix_to_mono_int16",
    "enumerate_input_devices",
    "export_capture_wav",
    "negotiate_capture_format",
    "normalize_pcm_to_target",
    "resample_mono_int16",
    "revalidate_selected_device",
    "select_input_device",
    "validate_pcm_format",
]
