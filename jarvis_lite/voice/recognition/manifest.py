"""Versioned speech-model manifest loading, validation, and local receipt persistence."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from jarvis_lite.voice.recognition.errors import SttError
from jarvis_lite.voice.recognition.models import (
    SpeechModelManifest,
    SttLocalReceipt,
    WhisperModelSpec,
    WhisperRuntimeSpec,
)


def _require_str(raw: dict[str, Any], key: str, *, allow_empty: bool = False) -> str:
    val = raw.get(key)
    if not isinstance(val, str) or (not allow_empty and not val.strip()):
        raise SttError("STT_ASSETS_MISSING", f"Invalid or missing string field '{key}' in STT manifest.")
    return val.strip()


def _require_pos_int(raw: dict[str, Any], key: str) -> int:
    val = raw.get(key)
    if isinstance(val, bool) or not isinstance(val, int) or val <= 0:
        raise SttError("STT_ASSETS_MISSING", f"Invalid positive integer '{key}' in STT manifest.")
    return int(val)


def load_speech_manifest(path: Path) -> SpeechModelManifest:
    """Load and strictly validate pinned Whisper Tiny & whisper.cpp manifest JSON."""
    if not path.exists():
        raise SttError("STT_ASSETS_MISSING", f"Speech model manifest not found: {path}")
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise SttError("STT_ASSETS_MISSING", f"Failed to read STT manifest: {exc}") from exc

    if not isinstance(raw, dict) or raw.get("schema_version") != 1:
        raise SttError("STT_ASSETS_MISSING", "Unsupported speech manifest schema_version (expected 1).")

    raw_models = raw.get("models")
    if not isinstance(raw_models, dict) or not raw_models:
        raise SttError("STT_ASSETS_MISSING", "Speech manifest missing 'models' entries.")

    parsed_models: dict[str, WhisperModelSpec] = {}
    for mid, mraw in raw_models.items():
        if not isinstance(mraw, dict):
            raise SttError("STT_ASSETS_MISSING", f"Malformed model entry '{mid}' in STT manifest.")
        multilingual = bool(mraw.get("multilingual", False))
        filename = _require_str(mraw, "filename")
        if not multilingual or ".en." in filename.lower():
            raise SttError(
                "STT_MODEL_FORMAT_INVALID",
                f"Speech model '{filename}' must be multilingual (English-only models like tiny.en are disallowed).",
            )
        parsed_models[mid] = WhisperModelSpec(
            model_id=_require_str(mraw, "model_id"),
            display_name=_require_str(mraw, "display_name"),
            model_family=_require_str(mraw, "model_family"),
            multilingual=True,
            quantization=_require_str(mraw, "quantization"),
            source_repository=_require_str(mraw, "source_repository"),
            repository_url=_require_str(mraw, "repository_url"),
            source_revision=_require_str(mraw, "source_revision"),
            filename=filename,
            relative_path=_require_str(mraw, "relative_path"),
            download_url=_require_str(mraw, "download_url"),
            expected_size_bytes=_require_pos_int(mraw, "expected_size_bytes"),
            expected_sha256=_require_str(mraw, "expected_sha256").lower(),
            license=_require_str(mraw, "license"),
            license_url=_require_str(mraw, "license_url"),
            license_path=_require_str(mraw, "license_path"),
        )

    rraw = raw.get("runtime")
    if not isinstance(rraw, dict):
        raise SttError("STT_RUNTIME_MISSING", "Speech manifest missing 'runtime' section.")

    rt = WhisperRuntimeSpec(
        runtime_id=_require_str(rraw, "runtime_id"),
        runtime_release=_require_str(rraw, "runtime_release"),
        runtime_release_url=_require_str(rraw, "runtime_release_url"),
        runtime_archive_name=_require_str(rraw, "runtime_archive_name"),
        runtime_download_url=_require_str(rraw, "runtime_download_url"),
        runtime_archive_size_bytes=_require_pos_int(rraw, "runtime_archive_size_bytes"),
        runtime_archive_sha256=_require_str(rraw, "runtime_archive_sha256").lower(),
        runtime_directory=_require_str(rraw, "runtime_directory"),
        executable_name=_require_str(rraw, "executable_name"),
        runtime_license=_require_str(rraw, "runtime_license"),
        estimated_ram_mb=_require_pos_int(rraw, "estimated_ram_mb"),
        estimated_extracted_runtime_mb=_require_pos_int(rraw, "estimated_extracted_runtime_mb"),
        free_disk_reserve_mb=_require_pos_int(rraw, "free_disk_reserve_mb"),
    )
    default_id = _require_str(raw, "default_model_id")
    if default_id not in parsed_models:
        raise SttError("STT_ASSETS_MISSING", f"default_model_id '{default_id}' missing from manifest models.")
    return SpeechModelManifest(schema_version=1, default_model_id=default_id, models=parsed_models, runtime=rt)


def load_stt_local_receipt(path: Path) -> SttLocalReceipt | None:
    """Read local installed STT verification receipt, or return None if absent/invalid."""
    if not path.exists():
        return None
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict) or raw.get("schema_version") != 1:
            return None
        return SttLocalReceipt(
            schema_version=1,
            model_id=str(raw["model_id"]),
            model_path=str(raw["model_path"]),
            model_size_bytes=int(raw["model_size_bytes"]),
            model_sha256=str(raw["model_sha256"]).lower(),
            runtime_release=str(raw["runtime_release"]),
            runtime_archive_digest=str(raw["runtime_archive_digest"]).lower(),
            executable_path=str(raw["executable_path"]),
            executable_digest=str(raw["executable_digest"]).lower(),
            required_runtime_files={str(k): str(v).lower() for k, v in (raw.get("required_runtime_files") or {}).items()},
            verified_at=str(raw["verified_at"]),
            source_type=str(raw["source_type"]),
        )
    except Exception:  # noqa: BLE001
        return None


def save_stt_local_receipt(path: Path, receipt: SttLocalReceipt) -> None:
    """Atomically write local STT verification receipt inside models/stt/."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(receipt.to_dict(), indent=2), encoding="utf-8")
    os.replace(tmp, path)
