"""Phase 06 Part 6.5 optional Hey Jarvis wake-word subsystem."""

from jarvis_lite.voice.wakeword.activation_controller import WakeActivationController
from jarvis_lite.voice.wakeword.asset_manager import (
    import_offline_wakeword_assets,
    load_wakeword_manifest,
    plan_wakeword_preparation,
    verify_wakeword_assets,
)
from jarvis_lite.voice.wakeword.detector import WakeDebounceDetector
from jarvis_lite.voice.wakeword.diagnostics import collect_wakeword_diagnostics
from jarvis_lite.voice.wakeword.lifecycle import WAKE_TRANSITIONS, validate_wake_transition
from jarvis_lite.voice.wakeword.models import (
    WakeAssetPrepPlan,
    WakeAssetVerificationReport,
    WakeCaptureOutcome,
    WakeFramePrediction,
    WakewordLifecycleState,
)
from jarvis_lite.voice.wakeword.openwakeword_backend import (
    OpenWakeWordProvider,
    probe_openwakeword_dependencies,
)
from jarvis_lite.voice.wakeword.provider import (
    WAKE_FRAME_BYTES,
    WAKE_FRAME_SAMPLES,
    BaseWakeWordProvider,
    DisabledWakeProvider,
    FakeWakeWordProvider,
    WakeFrameAssembler,
)
from jarvis_lite.voice.wakeword.resource_policy import (
    WakeResourceDecision,
    evaluate_wake_resource_admission,
)

__all__ = [
    "BaseWakeWordProvider",
    "DisabledWakeProvider",
    "FakeWakeWordProvider",
    "OpenWakeWordProvider",
    "WAKE_FRAME_BYTES",
    "WAKE_FRAME_SAMPLES",
    "WAKE_TRANSITIONS",
    "WakeActivationController",
    "WakeAssetPrepPlan",
    "WakeAssetVerificationReport",
    "WakeCaptureOutcome",
    "WakeDebounceDetector",
    "WakeFrameAssembler",
    "WakeFramePrediction",
    "WakeResourceDecision",
    "WakewordLifecycleState",
    "collect_wakeword_diagnostics",
    "evaluate_wake_resource_admission",
    "import_offline_wakeword_assets",
    "load_wakeword_manifest",
    "plan_wakeword_preparation",
    "probe_openwakeword_dependencies",
    "validate_wake_transition",
    "verify_wakeword_assets",
]
