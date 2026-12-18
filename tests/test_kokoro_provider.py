"""Tests for Direct Kokoro ONNX adapter, input bounds, style indexing, and English/Hindi routing."""

from __future__ import annotations

import json
import struct
import tempfile
import unittest
from pathlib import Path

from jarvis_lite.core.application import JarvisApplication
from jarvis_lite.core.resource_budget import ResourceBudgetManager
from jarvis_lite.voice.synthesis.asset_manager import import_offline_tts_assets
from jarvis_lite.voice.synthesis.kokoro_provider import KokoroOnnxProvider
from jarvis_lite.voice.synthesis.models import SpeechRequest, TtsSynthesisStatus
from jarvis_lite.voice.synthesis.onnx_session import DirectKokoroOnnxSession
from jarvis_lite.voice.synthesis.phonemizer import DualFrontendPhonemizer


class _MockOnnxSession:
    def __init__(self) -> None:
        self.calls: list[dict[str, object]] = []

    def run(self, *, token_ids, style_vector, speed):
        self.calls.append({"token_ids": token_ids, "style_len": len(style_vector), "speed": speed})
        return [0.1, -0.1, 0.2, -0.2] * 600  # 2400 samples = 100ms @ 24kHz


class _MockPhonBackend:
    def phonemize(self, texts: list[str], strip: bool = True) -> list[str]:
        return ["a b a b"]


class TestKokoroProvider(unittest.TestCase):
    def test_kokoro_mocked_cpu_inference_and_input_limits(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            src = tmp / "src"
            (src / "voices").mkdir(parents=True)
            (src / "model_quantized.onnx").write_bytes(b"ONNX" * 400)
            (src / "config.json").write_text(json.dumps({"vocab": {"a": 1, "b": 2, " ": 3}}), encoding="utf-8")
            vec = struct.pack("<256f", *([0.05] * 256)) * 20
            (src / "voices" / "bm_george.bin").write_bytes(vec)
            (src / "voices" / "hm_omega.bin").write_bytes(vec)

            proj = tmp / "proj"
            (proj / "models" / "tts" / "kokoro").mkdir(parents=True)
            (proj / "models" / "tts" / "kokoro" / "manifest.example.json").write_text(
                Path("models/tts/kokoro/manifest.example.json").read_text(encoding="utf-8"),
                encoding="utf-8",
            )
            (proj / "config").mkdir(parents=True)
            (proj / "config" / "voice_presets.json").write_text(
                Path("config/voice_presets.json").read_text(encoding="utf-8"),
                encoding="utf-8",
            )

            app = JarvisApplication(project_root=Path("."))
            snap = app.initialize(runtime_overrides={"voice": {"tts": {"enabled": True}}})
            try:
                import_offline_tts_assets(
                    config=snap.config.voice.tts.kokoro,
                    project_root=proj,
                    source_dir=src,
                    approve_manual_digest=True,
                )
                mock_ort = _MockOnnxSession()
                sess = DirectKokoroOnnxSession(
                    config=snap.config.voice.tts.kokoro,
                    project_root=proj,
                    session_factory=lambda _cfg: mock_ort,
                )
                phon = DualFrontendPhonemizer(
                    vocab={"a": 1, "b": 2, " ": 3},
                    backend_factory=lambda _lang: _MockPhonBackend(),
                )
                budget = ResourceBudgetManager(snap.config.performance, target_dir=proj)
                prov = KokoroOnnxProvider(
                    config=snap.config,
                    project_root=proj,
                    budget_manager=budget,
                    onnx_session=sess,
                    phonemizer=phon,
                )

                # Valid English synthesis
                res_en = prov.synthesize(
                    SpeechRequest(request_id="r1", text="Chrome is ready.", requested_language="en-gb", speed=1.1)
                )
                self.assertEqual(res_en.status, TtsSynthesisStatus.SYNTHESIZED)
                self.assertEqual(res_en.voice_id, "bm_george")
                self.assertEqual(res_en.sample_rate, 24000)
                self.assertAlmostEqual(res_en.audio_duration_ms, 100.0, delta=0.5)
                self.assertEqual(sess.active_providers, ("CPUExecutionProvider",))

                # Valid Hindi synthesis
                res_hi = prov.synthesize(
                    SpeechRequest(request_id="r2", text="क्रोम तैयार है।", requested_language="hi-in")
                )
                self.assertEqual(res_hi.status, TtsSynthesisStatus.SYNTHESIZED)
                self.assertEqual(res_hi.voice_id, "hm_omega")

                # Reject oversized text cleanly without truncation
                long_res = prov.synthesize(
                    SpeechRequest(request_id="r3", text="a" * 501, requested_language="en-gb")
                )
                self.assertEqual(long_res.error_code, "TTS_INPUT_TOO_LONG")
            finally:
                app.shutdown()
