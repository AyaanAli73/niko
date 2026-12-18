"""Niko Phase 06 Part 6.1 offline voice capture and signal foundation."""

from niko.voice.audio_buffer import BoundedAudioBuffer
from niko.voice.audio_format import negotiate_capture_format, validate_pcm_format
from niko.voice.backend import AudioBackend, FakeAudioBackend, RawAudioDeviceRecord
from niko.voice.capture import VoiceCaptureManager
from niko.voice.device_selection import revalidate_selected_device, select_input_device
from niko.voice.devices import enumerate_input_devices
from niko.voice.diagnostics import collect_voice_capture_diagnostics
from niko.voice.errors import VOICE_ERROR_CODES, VoiceCaptureError
from niko.voice.models import (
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
from niko.voice.push_to_talk import PushToTalkController
from niko.voice.resampler import (
    downmix_to_mono_int16,
    normalize_pcm_to_target,
    resample_mono_int16,
)
from niko.voice.signal_metrics import compute_signal_metrics
from niko.voice.sounddevice_backend import SoundDeviceAudioBackend
from niko.voice.wav_export import export_capture_wav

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
