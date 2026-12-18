"""Unit tests for pinned model manifest validation, hash pinning, and tampering rejection."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from jarvis_lite.brain.local_model.errors import MODEL_MANIFEST_INVALID, LocalModelError
from jarvis_lite.brain.local_model.manifest import load_manifest, validate_manifest_dict
from jarvis_lite.config.paths import resolve_project_root


def test_repo_manifest_example_loads_cleanly_with_pinned_hashes() -> None:
    root = resolve_project_root()
    manifest = load_manifest(root / "models" / "manifest.example.json")
    assert manifest.schema_version == 1
    assert manifest.model_id == "qwen2_5_0_5b_instruct_q4_k_m"
    assert len(manifest.sha256) == 64
    assert manifest.expected_size_bytes == 491400032
    assert len(manifest.runtime_archive_sha256) == 64
    assert manifest.runtime_archive_size_bytes == 25741203
    assert manifest.download_url.startswith("https://huggingface.co/")
    assert manifest.runtime_download_url.startswith("https://github.com/ggml-org/llama.cpp/")


def test_manifest_rejects_unpinned_or_insecure_fields(tmp_path: Path) -> None:
    root = resolve_project_root()
    base = json.loads((root / "models" / "manifest.example.json").read_text(encoding="utf-8"))

    # HTTP non-TLS download URL
    bad_http = dict(base)
    bad_http["download_url"] = "http://huggingface.co/model.gguf"
    with pytest.raises(LocalModelError) as exc1:
        validate_manifest_dict(bad_http)
    assert exc1.value.error_code == MODEL_MANIFEST_INVALID

    # Path traversal in relative_path
    bad_path = dict(base)
    bad_path["relative_path"] = "models/../../../evil.gguf"
    with pytest.raises(LocalModelError) as exc2:
        validate_manifest_dict(bad_path)
    assert exc2.value.error_code == MODEL_MANIFEST_INVALID

    # Bad SHA-256 format
    bad_sha = dict(base)
    bad_sha["sha256"] = "not-a-valid-sha"
    with pytest.raises(LocalModelError) as exc3:
        validate_manifest_dict(bad_sha)
    assert exc3.value.error_code == MODEL_MANIFEST_INVALID

    # Forbidden executable field
    bad_key = dict(base)
    bad_key["shell_command"] = "calc.exe"
    with pytest.raises(LocalModelError) as exc4:
        validate_manifest_dict(bad_key)
    assert exc4.value.error_code == MODEL_MANIFEST_INVALID
