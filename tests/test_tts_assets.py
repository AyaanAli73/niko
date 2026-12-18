"""Tests for Kokoro 82M ONNX & voice asset manifest, hash verification, and safety guards."""

from __future__ import annotations

import json
import struct
import tempfile
import unittest
from pathlib import Path

from jarvis_lite.core.application import JarvisApplication
from jarvis_lite.voice.synthesis.asset_manager import (
    import_offline_tts_assets,
    plan_tts_asset_preparation,
    validate_kokoro_voice_bin,
    verify_tts_assets,
)
from jarvis_lite.voice.synthesis.errors import TtsError


def _create_fake_kokoro_dir(root: Path, *, corrupt_bin: bool = False) -> Path:
    src = root / "kokoro_src"
    (src / "voices").mkdir(parents=True)
    (src / "model_quantized.onnx").write_bytes(b"ONNX_FAKE_HEADER" * 200)
    (src / "config.json").write_text(json.dumps({"vocab": {"a": 1, "b": 2, " ": 3}}), encoding="utf-8")
    if corrupt_bin:
        (src / "voices" / "bm_george.bin").write_bytes(b"\x00" * 100)
    else:
        vec = struct.pack("<256f", *([0.01] * 256)) * 10
        (src / "voices" / "bm_george.bin").write_bytes(vec)
        (src / "voices" / "hm_omega.bin").write_bytes(vec)
    return src


class TestTtsAssets(unittest.TestCase):
    def test_plan_discloses_licenses_and_manual_digest_approval(self) -> None:
        app = JarvisApplication(project_root=Path("."))
        snap = app.initialize()
        try:
            plan = plan_tts_asset_preparation(
                config=snap.config.voice.tts.kokoro,
                project_root=Path("."),
            )
            self.assertEqual(plan.model_id, "kokoro-82m-v1.0-onnx-quantized")
            self.assertIn("bm_george", plan.default_voices)
            self.assertIn("hm_omega", plan.default_voices)
            self.assertTrue(plan.requires_manual_digest_approval)
            self.assertEqual(plan.licenses.get("model"), "Apache-2.0")
            self.assertIn("GPL", plan.licenses.get("phonemizer", ""))
        finally:
            app.shutdown()

    def test_offline_import_and_tamper_detection(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            src = _create_fake_kokoro_dir(tmp)
            proj = tmp / "proj"
            (proj / "models" / "tts" / "kokoro").mkdir(parents=True)
            manifest_src = Path("models/tts/kokoro/manifest.example.json").read_text(encoding="utf-8")
            (proj / "models" / "tts" / "kokoro" / "manifest.example.json").write_text(manifest_src, encoding="utf-8")

            app = JarvisApplication(project_root=Path("."))
            snap = app.initialize(
                runtime_overrides={
                    "voice": {
                        "tts": {
                            "kokoro": {
                                "model_path": "models/tts/kokoro/model_quantized.onnx",
                                "manifest_path": "models/tts/kokoro/manifest.example.json",
                                "local_receipt_path": "models/tts/kokoro/manifest.local.json",
                            }
                        }
                    }
                }
            )
            try:
                kcfg = snap.config.voice.tts.kokoro
                with self.assertRaises(TtsError) as ctx_unauth:
                    import_offline_tts_assets(
                        config=kcfg, project_root=proj, source_dir=src, approve_manual_digest=False
                    )
                self.assertEqual(ctx_unauth.exception.error_code, "TTS_DOWNLOAD_NOT_AUTHORIZED")

                rep = import_offline_tts_assets(
                    config=kcfg, project_root=proj, source_dir=src, approve_manual_digest=True
                )
                self.assertTrue(rep.verified)
                self.assertIn("bm_george", rep.verified_voices)
                self.assertIn("hm_omega", rep.verified_voices)

                # Tamper ONNX model bytes -> deep hash verify must reject!
                (proj / "models" / "tts" / "kokoro" / "model_quantized.onnx").write_bytes(b"TAMPERED" * 300)
                bad_rep = verify_tts_assets(config=kcfg, project_root=proj, deep_hash_verify=True)
                self.assertFalse(bad_rep.verified)
            finally:
                app.shutdown()

    def test_invalid_voice_binary_size_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            bad_bin = Path(td) / "bad.bin"
            bad_bin.write_bytes(b"\x00" * 100)
            ok, _rows, _msg = validate_kokoro_voice_bin(bad_bin)
            self.assertFalse(ok)

    def test_tokenizer_json_vocab_fallback_for_onnx_community_layout(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            src = _create_fake_kokoro_dir(tmp)
            # Mimic onnx-community/Kokoro-82M-v1.0-ONNX: config.json has only model_type; vocab is in tokenizer.json
            (src / "config.json").write_text(json.dumps({"model_type": "style_text_to_speech_2"}), encoding="utf-8")
            (src / "tokenizer.json").write_text(
                json.dumps({"model": {"vocab": {"$": 0, "a": 1, "b": 2, " ": 3}}}),
                encoding="utf-8",
            )
            proj = tmp / "proj"
            (proj / "models" / "tts" / "kokoro").mkdir(parents=True)
            manifest_src = Path("models/tts/kokoro/manifest.example.json").read_text(encoding="utf-8")
            (proj / "models" / "tts" / "kokoro" / "manifest.example.json").write_text(manifest_src, encoding="utf-8")

            app = JarvisApplication(project_root=Path("."))
            snap = app.initialize()
            try:
                kcfg = snap.config.voice.tts.kokoro
                rep = import_offline_tts_assets(
                    config=kcfg, project_root=proj, source_dir=src, approve_manual_digest=True
                )
                self.assertTrue(rep.verified)
                self.assertEqual(rep.vocab_size, 4)

                # Removing tokenizer.json without inline config.json vocab must fail cleanly
                (proj / "models" / "tts" / "kokoro" / "tokenizer.json").unlink()
                bad_rep = verify_tts_assets(config=kcfg, project_root=proj, deep_hash_verify=False)
                self.assertFalse(bad_rep.verified)
            finally:
                app.shutdown()
