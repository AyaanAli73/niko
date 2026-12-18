"""CPU-only Direct ONNX Runtime adapter for Kokoro-82M v1.0 (Python 3.14.4 compatible)."""

from __future__ import annotations

import importlib.util
import struct
from pathlib import Path
from typing import Any

from jarvis_lite.config.schema import VoiceTtsKokoroConfig
from jarvis_lite.voice.synthesis.asset_manager import (
    extract_kokoro_vocab,
    validate_kokoro_voice_bin,
)
from jarvis_lite.voice.synthesis.errors import TtsError


def probe_onnxruntime_tts_dependencies() -> tuple[bool, bool, str]:
    """Inspect onnxruntime (CPUExecutionProvider) + numpy without touching GPU or PyTorch."""
    ort_spec = importlib.util.find_spec("onnxruntime")
    np_spec = importlib.util.find_spec("numpy")
    if ort_spec is None or np_spec is None:
        missing = [n for n, sp in (("onnxruntime", ort_spec), ("numpy", np_spec)) if sp is None]
        return False, False, f"Optional ONNX TTS packages missing in .venv: {', '.join(missing)}."
    try:
        import numpy  # type: ignore[import-not-found]
        import onnxruntime as ort  # type: ignore[import-not-found]

        provs = list(ort.get_available_providers())
        if "CPUExecutionProvider" not in provs:
            return True, False, f"onnxruntime missing CPUExecutionProvider (available={provs})."
        return True, True, f"onnxruntime=={ort.__version__} (CPUExecutionProvider) + numpy=={numpy.__version__} ready."
    except Exception as exc:  # noqa: BLE001
        return True, False, f"onnxruntime/numpy import failed under Python 3.14: {exc}"


class DirectKokoroOnnxSession:
    """Loads verified Kokoro v1.0 ONNX & float32 voice embeddings strictly on CPUExecutionProvider."""

    def __init__(
        self,
        *,
        config: VoiceTtsKokoroConfig,
        project_root: Path,
        session_factory: Any = None,
    ) -> None:
        self._config = config
        self._project_root = Path(project_root).resolve()
        self._session_factory = session_factory
        self._session: Any = None
        self._vocab: dict[str, int] | None = None
        self._voice_cache: dict[str, list[tuple[float, ...]]] = {}
        self._active_providers: tuple[str, ...] = ()

    @property
    def is_loaded(self) -> bool:
        return self._session is not None

    @property
    def active_providers(self) -> tuple[str, ...]:
        return self._active_providers

    def load_vocab(self) -> dict[str, int]:
        if self._vocab is not None:
            return self._vocab
        cfg_p = (self._project_root / "models" / "tts" / "kokoro" / "config.json").resolve()
        if not cfg_p.is_file():
            raise TtsError("TTS_ASSETS_MISSING", f"Kokoro config.json missing: {cfg_p}")
        tok_p = (self._project_root / "models" / "tts" / "kokoro" / "tokenizer.json").resolve()
        vocab, _src_name, err = extract_kokoro_vocab(cfg_p, tok_p)
        if vocab is None:
            raise TtsError("TTS_ASSETS_MISSING", err or "Kokoro vocabulary missing.")
        self._vocab = vocab
        return self._vocab

    def initialize(self) -> None:
        if self._session is not None:
            return
        if self._session_factory is not None:
            self._session = self._session_factory(self._config)
            self._active_providers = ("CPUExecutionProvider",)
            return

        ok, compat, note = probe_onnxruntime_tts_dependencies()
        if not ok or not compat:
            raise TtsError("TTS_DEPENDENCY_MISSING" if not ok else "TTS_SYNTHESIS_FAILED", note)

        import onnxruntime as ort  # type: ignore[import-not-found]

        model_p = Path(self._config.model_path)
        if not model_p.is_absolute():
            model_p = (self._project_root / model_p).resolve()
        if not model_p.is_file():
            raise TtsError("TTS_ASSETS_MISSING", f"Kokoro ONNX file missing: {model_p}")

        opts = ort.SessionOptions()
        opts.intra_op_num_threads = int(self._config.cpu_threads)
        opts.inter_op_num_threads = int(self._config.inter_op_threads)

        sess = ort.InferenceSession(
            str(model_p),
            sess_options=opts,
            providers=["CPUExecutionProvider"],
        )
        active = tuple(sess.get_providers())
        if "CPUExecutionProvider" not in active:
            raise TtsError("TTS_SYNTHESIS_FAILED", f"Unexpected ONNX execution providers: {active}")

        input_names = {inp.name for inp in sess.get_inputs()}
        required_inputs = {"input_ids", "style", "speed"}
        if not required_inputs.issubset(input_names):
            # Support tokens alias in older v0 exports while preferring documented input_ids
            if "tokens" not in input_names:
                raise TtsError(
                    "TTS_SYNTHESIS_FAILED",
                    f"Unexpected Kokoro ONNX model inputs {sorted(input_names)} (expected input_ids, style, speed).",
                )

        self._session = sess
        self._active_providers = active

    def load_voice_style_row(self, *, voice_id: str, voice_bin_path: Path, phoneme_length: int) -> list[float]:
        if voice_id not in self._voice_cache:
            ok_v, rows, msg = validate_kokoro_voice_bin(voice_bin_path)
            if not ok_v:
                raise TtsError("TTS_ASSETS_MISSING", msg)
            raw = voice_bin_path.read_bytes()
            table: list[tuple[float, ...]] = []
            for r in range(rows):
                off = r * 256 * 4
                table.append(struct.unpack("<256f", raw[off : off + 256 * 4]))
            self._voice_cache[voice_id] = table

        mat = self._voice_cache[voice_id]
        idx = max(0, min(int(phoneme_length), len(mat) - 1))
        return list(mat[idx])

    def run_inference(
        self,
        *,
        token_ids: tuple[int, ...],
        style_vector: list[float],
        speed: float,
    ) -> list[float]:
        if self._session is None:
            self.initialize()
        if self._session_factory is not None:
            return list(
                self._session.run(
                    token_ids=token_ids,
                    style_vector=style_vector,
                    speed=speed,
                )
            )

        import numpy as np  # type: ignore[import-not-found]

        input_names = {inp.name for inp in self._session.get_inputs()}
        id_key = "input_ids" if "input_ids" in input_names else "tokens"
        feeds = {
            id_key: np.asarray([token_ids], dtype=np.int64),
            "style": np.asarray([style_vector], dtype=np.float32),
            "speed": np.asarray([float(speed)], dtype=np.float32),
        }
        outputs = self._session.run(None, feeds)
        arr = np.asarray(outputs[0], dtype=np.float32).reshape(-1)
        return arr.tolist()

    def unload(self) -> None:
        self._session = None
        self._voice_cache.clear()
        self._active_providers = ()
