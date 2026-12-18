"""Optional openWakeWord ONNX CPU provider and Python 3.14 dependency prober."""

from __future__ import annotations

import importlib.util
import struct
from pathlib import Path
from typing import Any

from jarvis_lite.config.schema import VoiceWakewordConfig
from jarvis_lite.voice.wakeword.provider import WAKE_FRAME_BYTES, BaseWakeWordProvider


def probe_openwakeword_dependencies() -> tuple[bool, bool, str]:
    """Inspect openwakeword + CPU onnxruntime availability without installing or downloading."""
    oww_spec = importlib.util.find_spec("openwakeword")
    ort_spec = importlib.util.find_spec("onnxruntime")
    if oww_spec is None or ort_spec is None:
        missing = []
        if oww_spec is None:
            missing.append("openwakeword")
        if ort_spec is None:
            missing.append("onnxruntime")
        return (
            False,
            False,
            f"Optional wake-word dependencies missing in .venv: {', '.join(missing)}.",
        )
    try:
        import onnxruntime as ort  # type: ignore[import-not-found]
        import openwakeword  # type: ignore[import-not-found]

        providers = list(ort.get_available_providers())
        if "CPUExecutionProvider" not in providers:
            return True, False, "onnxruntime lacks CPUExecutionProvider."
        _ = getattr(openwakeword, "Model", None)
        return True, True, "openwakeword + onnxruntime CPUExecutionProvider importable."
    except Exception as exc:  # noqa: BLE001
        return True, False, f"openwakeword/onnxruntime native probe failed: {exc}"


class OpenWakeWordProvider(BaseWakeWordProvider):
    """CPU-only ONNX openWakeWord provider loading strictly verified local models."""

    provider_id = "openwakeword"
    phrase_id = "hey_jarvis"

    def __init__(
        self,
        *,
        config: VoiceWakewordConfig,
        project_root: Path,
    ) -> None:
        self._config = config
        self._project_root = Path(project_root).resolve()
        self._model: Any = None
        self._initialized = False
        self._last_error: str | None = None

    def is_available(self) -> bool:
        if not self._config.enabled:
            return False
        installed, compat, _msg = probe_openwakeword_dependencies()
        if not installed or not compat:
            return False
        from jarvis_lite.voice.wakeword.asset_manager import verify_wakeword_assets

        rep = verify_wakeword_assets(
            config=self._config,
            project_root=self._project_root,
            deep_hash_verify=False,
        )
        return rep.verified

    def initialize(self) -> bool:
        if self._initialized and self._model is not None:
            return True
        installed, compat, dep_msg = probe_openwakeword_dependencies()
        if not installed or not compat:
            self._last_error = dep_msg
            return False

        from jarvis_lite.voice.wakeword.asset_manager import (
            load_wakeword_manifest,
            verify_wakeword_assets,
        )

        rep = verify_wakeword_assets(
            config=self._config,
            project_root=self._project_root,
            deep_hash_verify=True,
        )
        if not rep.verified:
            self._last_error = "; ".join(rep.issues)
            return False

        mpath = Path(self._config.manifest_path)
        if not mpath.is_absolute():
            mpath = (self._project_root / mpath).resolve()
        manifest = load_wakeword_manifest(mpath)
        assets = manifest.get("assets", {})
        hey_path = (self._project_root / str(assets["hey_jarvis_v0.1.onnx"]["relative_path"])).resolve()
        mel_path = (self._project_root / str(assets["melspectrogram.onnx"]["relative_path"])).resolve()
        emb_path = (self._project_root / str(assets["embedding_model.onnx"]["relative_path"])).resolve()

        try:
            from openwakeword.model import Model  # type: ignore[import-not-found]

            self._model = Model(
                wakeword_models=[str(hey_path)],
                inference_framework="onnx",
                melspec_model_path=str(mel_path),
                embedding_model_path=str(emb_path),
            )
            self._initialized = True
            self._last_error = None
            return True
        except Exception as exc:  # noqa: BLE001
            self._last_error = f"Failed initializing openWakeWord ONNX session: {exc}"
            self._model = None
            self._initialized = False
            return False

    def process_audio_frame(self, frame_pcm: bytes) -> float:
        if not self._initialized or self._model is None:
            return 0.0
        if len(frame_pcm) != WAKE_FRAME_BYTES:
            raise ValueError(f"Expected {WAKE_FRAME_BYTES} PCM bytes (80ms @ 16kHz), got {len(frame_pcm)}.")
        import numpy as np  # type: ignore[import-not-found]

        samples = struct.unpack(f"<{len(frame_pcm) // 2}h", frame_pcm)
        arr = np.asarray(samples, dtype=np.int16)
        preds = self._model.predict(arr)
        if isinstance(preds, dict) and preds:
            score = max(float(v) for v in preds.values())
            return max(0.0, min(1.0, score))
        return 0.0

    def reset(self) -> None:
        if self._model is not None and hasattr(self._model, "reset"):
            try:
                self._model.reset()
            except Exception:  # noqa: BLE001
                pass

    def get_status(self) -> dict[str, Any]:
        installed, compat, dep_note = probe_openwakeword_dependencies()
        return {
            "provider_id": self.provider_id,
            "phrase_id": self.phrase_id,
            "inference_backend": self._config.inference_backend,
            "use_gpu": False,
            "dependencies_installed": installed,
            "dependencies_compatible": compat,
            "dependency_note": dep_note,
            "initialized": self._initialized,
            "last_error": self._last_error,
        }

    def shutdown(self) -> None:
        self._model = None
        self._initialized = False
