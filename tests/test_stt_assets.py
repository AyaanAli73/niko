"""Tests for Whisper Tiny manifest validation, integrity checks, and offline import."""

from __future__ import annotations

import hashlib
import json
import tempfile
import unittest
import zipfile
from pathlib import Path

from jarvis_lite.config.schema import VoiceSttConfig
from jarvis_lite.voice.recognition.asset_manager import (
    _is_approved_host,
    import_offline_stt_assets,
    load_speech_manifest,
    plan_stt_asset_preparation,
    validate_ggml_model_header,
    verify_stt_assets,
)
from jarvis_lite.voice.recognition.errors import SttError


def _write_fake_manifest(
    root: Path,
    *,
    model_bytes: bytes,
    runtime_zip_bytes: bytes,
    multilingual: bool = True,
    filename: str = "ggml-tiny.bin",
) -> tuple[Path, str, str]:
    model_sha = hashlib.sha256(model_bytes).hexdigest()
    zip_sha = hashlib.sha256(runtime_zip_bytes).hexdigest()
    manifest_dir = root / "models" / "stt"
    manifest_dir.mkdir(parents=True, exist_ok=True)
    m_path = manifest_dir / "manifest.example.json"
    m_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "default_model_id": "whisper_tiny_multilingual",
                "models": {
                    "whisper_tiny_multilingual": {
                        "model_id": "whisper_tiny_multilingual",
                        "display_name": "Whisper Tiny Test",
                        "model_family": "whisper",
                        "multilingual": multilingual,
                        "quantization": "f16",
                        "source_repository": "ggerganov/whisper.cpp",
                        "repository_url": "https://huggingface.co/ggerganov/whisper.cpp",
                        "source_revision": "main",
                        "filename": filename,
                        "relative_path": f"models/stt/{filename}",
                        "download_url": f"https://huggingface.co/ggerganov/whisper.cpp/resolve/main/{filename}",
                        "expected_size_bytes": len(model_bytes),
                        "expected_sha256": model_sha,
                        "license": "MIT",
                        "license_url": "https://huggingface.co/ggerganov/whisper.cpp/raw/main/LICENSE",
                        "license_path": "models/licenses/whisper-cpp-LICENSE.txt",
                    }
                },
                "runtime": {
                    "runtime_id": "whisper_cpp_win_x64_cpu",
                    "runtime_release": "b5907",
                    "runtime_release_url": "https://github.com/ggml-org/whisper.cpp/releases/tag/b5907",
                    "runtime_archive_name": "whisper-bin-x64.zip",
                    "runtime_download_url": "https://github.com/ggml-org/whisper.cpp/releases/download/b5907/whisper-bin-x64.zip",
                    "runtime_archive_size_bytes": len(runtime_zip_bytes),
                    "runtime_archive_sha256": zip_sha,
                    "runtime_directory": "runtimes/whisper_cpp",
                    "executable_name": "whisper-cli.exe",
                    "runtime_license": "MIT",
                    "estimated_ram_mb": 260,
                    "estimated_extracted_runtime_mb": 12,
                    "free_disk_reserve_mb": 128,
                },
            }
        ),
        encoding="utf-8",
    )
    return m_path, model_sha, zip_sha


def _make_runtime_zip(tmp: Path) -> bytes:
    z_path = tmp / "rt.zip"
    with zipfile.ZipFile(z_path, "w") as zf:
        zf.writestr("Release/whisper-cli.exe", b"MZ" + b"\x00" * 64)
        zf.writestr("Release/whisper.dll", b"MZ" + b"\x01" * 64)
        zf.writestr("Release/ggml-base.dll", b"MZ" + b"\x02" * 64)
    return z_path.read_bytes()


class TestSttAssets(unittest.TestCase):
    def test_rejects_english_only_model_manifest(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            z_bytes = _make_runtime_zip(root)
            m_bytes = b"lmgg" + b"\x00" * 128
            m_path, _, _ = _write_fake_manifest(
                root, model_bytes=m_bytes, runtime_zip_bytes=z_bytes, multilingual=False, filename="ggml-tiny.en.bin"
            )
            with self.assertRaises(SttError) as ctx:
                load_speech_manifest(m_path)
            self.assertEqual(ctx.exception.error_code, "STT_MODEL_FORMAT_INVALID")

    def test_offline_import_verify_and_tamper_detection(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            z_bytes = _make_runtime_zip(root)
            m_bytes = b"ggml" + b"\xaa" * 256
            _write_fake_manifest(root, model_bytes=m_bytes, runtime_zip_bytes=z_bytes)

            staged_model = root / "staging" / "ggml-tiny.bin"
            staged_zip = root / "staging" / "whisper-bin-x64.zip"
            staged_model.parent.mkdir(parents=True)
            staged_model.write_bytes(m_bytes)
            staged_zip.write_bytes(z_bytes)

            cfg = VoiceSttConfig(enabled=True)
            plan = plan_stt_asset_preparation(config=cfg, project_root=root)
            self.assertFalse(plan.model_already_verified)
            self.assertIn("ggml-tiny.bin", plan.missing_assets)

            rep_imp = import_offline_stt_assets(
                config=cfg,
                project_root=root,
                model_source=staged_model,
                runtime_zip_source=staged_zip,
            )
            self.assertTrue(rep_imp.verified)
            self.assertTrue(rep_imp.receipt_present)
            from jarvis_lite.voice.recognition.manifest import load_stt_local_receipt

            rec = load_stt_local_receipt(root / cfg.local_receipt_path)
            self.assertIsNotNone(rec)
            assert rec is not None
            self.assertEqual(rec.source_type, "offline_import")

            ver = verify_stt_assets(config=cfg, project_root=root, deep_hash_verify=True)
            self.assertTrue(ver.verified)
            self.assertTrue(ver.model_verified)
            self.assertTrue(ver.runtime_verified)

            # Corrupt a DLL -> must catch digest tamper via local receipt!
            (root / "runtimes" / "whisper_cpp" / "whisper.dll").write_bytes(b"TAMPERED")
            ver_bad = verify_stt_assets(config=cfg, project_root=root, deep_hash_verify=True)
            self.assertFalse(ver_bad.verified)
            self.assertEqual(ver_bad.error_code, "STT_MODEL_HASH_MISMATCH")

    def test_invalid_ggml_magic_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "bad.bin"
            p.write_bytes(b"BAD!_NOT_GGML")
            ok, err = validate_ggml_model_header(p)
            self.assertFalse(ok)
            self.assertIn("GGML", err or "")

    def test_approved_host_allowlist(self) -> None:
        self.assertTrue(_is_approved_host("huggingface.co"))
        self.assertTrue(_is_approved_host("github.com"))
        self.assertTrue(_is_approved_host("objects.githubusercontent.com"))
        self.assertFalse(_is_approved_host("evil.example.com"))


if __name__ == "__main__":
    unittest.main()
