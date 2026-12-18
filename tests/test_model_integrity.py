"""Unit tests for streaming SHA-256 verification, GGUF header inspection, and path containment."""

from __future__ import annotations

import json
import struct
import zipfile
from pathlib import Path

import pytest

from jarvis_lite.brain.local_model.asset_manager import build_asset_plan, prepare_and_install_assets
from jarvis_lite.brain.local_model.errors import (
    MODEL_HASH_MISMATCH,
    MODEL_UNSAFE_ARCHIVE_ENTRY,
    LocalModelError,
)
from jarvis_lite.brain.local_model.integrity import (
    compute_streaming_sha256,
    validate_gguf_header,
    validate_safe_local_file,
    verify_all_assets,
)
from jarvis_lite.brain.local_model.manifest import validate_manifest_dict
from jarvis_lite.config.paths import resolve_project_root


def _make_dummy_gguf(path: Path, payload: bytes = b"dummy-weights") -> bytes:
    content = b"GGUF" + struct.pack("<I", 3) + payload
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    return content


def _make_manifest(tmp_path: Path, model_bytes: bytes, runtime_zip_bytes: bytes):
    root = resolve_project_root()
    base = json.loads((root / "models" / "manifest.example.json").read_text(encoding="utf-8"))
    model_sha = __import__("hashlib").sha256(model_bytes).hexdigest()
    rt_sha = __import__("hashlib").sha256(runtime_zip_bytes).hexdigest()
    base["expected_size_bytes"] = len(model_bytes)
    base["sha256"] = model_sha
    base["runtime_archive_size_bytes"] = len(runtime_zip_bytes)
    base["runtime_archive_sha256"] = rt_sha
    return validate_manifest_dict(base)


def test_gguf_header_and_streaming_sha256(tmp_path: Path) -> None:
    gguf_file = tmp_path / "models" / "llm" / "sample.gguf"
    _make_dummy_gguf(gguf_file)
    ok, ver, err = validate_gguf_header(gguf_file)
    assert ok is True
    assert ver == 3
    assert err is None
    assert len(compute_streaming_sha256(gguf_file)) == 64

    bad_file = tmp_path / "models" / "llm" / "bad.gguf"
    bad_file.write_bytes(b"NOT_GGUF_FORMAT")
    ok2, _ver2, err2 = validate_gguf_header(bad_file)
    assert ok2 is False
    assert err2 is not None


def test_partial_download_and_escape_rejected(tmp_path: Path) -> None:
    approved = tmp_path / "models"
    approved.mkdir()
    part_file = approved / "qwen.gguf.part"
    part_file.write_bytes(b"GGUF\x03\x00\x00\x00")
    ok, err = validate_safe_local_file(part_file, approved_dir=approved)
    assert ok is False
    assert "Incomplete download artifact" in (err or "")

    outside = tmp_path / "outside.gguf"
    outside.write_bytes(b"GGUF\x03\x00\x00\x00")
    ok2, err2 = validate_safe_local_file(outside, approved_dir=approved)
    assert ok2 is False
    assert "escapes" in (err2 or "")


def test_offline_import_and_corruption_rejection(tmp_path: Path) -> None:
    src_gguf = tmp_path / "src_model.gguf"
    model_bytes = _make_dummy_gguf(src_gguf)

    src_zip = tmp_path / "runtime.zip"
    with zipfile.ZipFile(src_zip, "w") as zf:
        zf.writestr("llama-bin/llama-server.exe", b"MZ-FAKE-EXE")
        zf.writestr("llama-bin/llama.dll", b"MZ-FAKE-DLL")
    zip_bytes = src_zip.read_bytes()

    manifest = _make_manifest(tmp_path, model_bytes, zip_bytes)
    lic = tmp_path / manifest.license_path
    lic.parent.mkdir(parents=True, exist_ok=True)
    lic.write_text("Apache License 2.0", encoding="utf-8")

    plan_before = build_asset_plan(project_root=tmp_path, manifest=manifest)
    assert manifest.filename in plan_before.missing_assets

    plan_after = prepare_and_install_assets(
        project_root=tmp_path,
        manifest=manifest,
        offline_model_source=src_gguf,
        offline_runtime_zip=src_zip,
    )
    assert plan_after.missing_assets == ()

    ver = verify_all_assets(project_root=tmp_path, manifest=manifest)
    assert ver.all_verified is True

    # Corrupt model fails integrity verification immediately
    installed = tmp_path / manifest.relative_path
    installed.write_bytes(b"GGUF" + struct.pack("<I", 3) + b"corrupted!!!")
    ver_bad = verify_all_assets(project_root=tmp_path, manifest=manifest)
    assert ver_bad.all_verified is False
    assert ver_bad.error_code == MODEL_HASH_MISMATCH


def test_zip_slip_archive_entry_blocked(tmp_path: Path) -> None:
    bad_zip = tmp_path / "evil.zip"
    with zipfile.ZipFile(bad_zip, "w") as zf:
        zf.writestr("../escape.exe", b"MZ")
    from jarvis_lite.brain.local_model.asset_manager import safe_extract_runtime_zip

    with pytest.raises(LocalModelError) as exc:
        safe_extract_runtime_zip(bad_zip, tmp_path / "rt")
    assert exc.value.error_code == MODEL_UNSAFE_ARCHIVE_ENTRY
