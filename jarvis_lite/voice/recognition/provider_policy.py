"""Speech provider capability contracts, readiness states, and Python 3.14 compatibility probing."""

from __future__ import annotations

import importlib.util
from dataclasses import asdict, dataclass
from enum import Enum
from typing import Any


class ProviderReadinessState(str, Enum):
    DISABLED = "DISABLED"
    DEPENDENCY_MISSING = "DEPENDENCY_MISSING"
    ASSETS_MISSING = "ASSETS_MISSING"
    INCOMPATIBLE = "INCOMPATIBLE"
    AVAILABLE = "AVAILABLE"
    OPERATIONALLY_VERIFIED = "OPERATIONALLY_VERIFIED"
    RESOURCE_BLOCKED = "RESOURCE_BLOCKED"
    FAILED = "FAILED"


REGISTERED_PROVIDER_IDS = frozenset({"whisper_cpp", "vosk_hi", "vosk_en_us", "vosk_en_in"})

VOSK_PROVIDER_LANGUAGE_MAP: dict[str, str] = {
    "vosk_hi": "hi",
    "vosk_en_us": "en-us",
    "vosk_en_in": "en-in",
}

VOSK_PROVIDER_MODEL_MAP: dict[str, str] = {
    "vosk_hi": "vosk-model-small-hi-0.22",
    "vosk_en_us": "vosk-model-small-en-us-0.15",
    "vosk_en_in": "vosk-model-small-en-in-0.4",
}


@dataclass(frozen=True)
class ProviderDescriptor:
    """Accurate static + inspected runtime state for one STT provider."""

    provider_id: str
    display_name: str
    implemented: bool
    enabled: bool
    state: ProviderReadinessState
    supported_languages: tuple[str, ...]
    supports_multilingual_hinglish: bool
    supports_partial_results: bool
    dependencies_satisfied: bool
    dependency_note: str
    assets_present: bool
    asset_verified: bool
    operational_verified: bool
    estimated_ram_mb: float
    model_id: str
    license: str
    limitations: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["state"] = self.state.value
        d["supported_languages"] = list(self.supported_languages)
        d["limitations"] = list(self.limitations)
        return d


def probe_vosk_dependency() -> tuple[bool, bool, str]:
    """Check Vosk wheel/import availability without auto-installing or spawning workers.

    Returns (installed, compatible, message).
    """
    spec = importlib.util.find_spec("vosk")
    if spec is None:
        return (
            False,
            False,
            (
                "Optional package 'vosk==0.3.45' is not installed in .venv "
                "(strict --only-binary=:all: resolution also notes transitive 'srt' lacks a binary wheel on PyPI)."
            ),
        )
    try:
        import vosk  # type: ignore[import-not-found]

        _ = getattr(vosk, "Model", None)
        _ = getattr(vosk, "KaldiRecognizer", None)
        if _ is None:
            return True, False, "Installed 'vosk' module lacks KaldiRecognizer API."
        return True, True, "Optional 'vosk' module imported cleanly."
    except Exception as exc:  # noqa: BLE001
        return True, False, f"Installed 'vosk' native load failed under Python 3.14: {exc}"
