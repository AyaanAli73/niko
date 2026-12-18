"""Versioned model manifest & local verification receipt persistence with strict validation."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from jarvis_lite.brain.local_model.errors import MODEL_MANIFEST_INVALID, LocalModelError
from jarvis_lite.brain.local_model.models import LocalAssetReceipt, ModelManifest

MANIFEST_SCHEMA_VERSION = 1
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_SAFE_REVISION_RE = re.compile(r"^[0-9a-f]{40}$")

_REQUIRED_MANIFEST_KEYS = frozenset(
    {
        "schema_version",
        "model_id",
        "display_name",
        "repository",
        "repository_url",
        "revision",
        "filename",
        "relative_path",
        "download_url",
        "architecture",
        "quantization",
        "expected_size_bytes",
        "sha256",
        "license",
        "license_url",
        "license_path",
        "runtime_id",
        "runtime_version",
        "runtime_release_url",
        "runtime_archive_name",
        "runtime_download_url",
        "runtime_archive_size_bytes",
        "runtime_archive_sha256",
        "runtime_directory",
        "executable_name",
        "runtime_license",
    }
)
_OPTIONAL_MANIFEST_KEYS = frozenset(
    {
        "estimated_ram_mb",
        "estimated_extracted_runtime_mb",
        "free_disk_reserve_mb",
    }
)
_ALLOWED_MANIFEST_KEYS = _REQUIRED_MANIFEST_KEYS | _OPTIONAL_MANIFEST_KEYS

_FORBIDDEN_UNSAFE_KEYS = frozenset(
    {
        "shell_command",
        "command",
        "executable_args",
        "python_code",
        "bypass_verification",
        "skip_hash",
    }
)


def _validate_safe_relative_subpath(rel: str, *, allowed_prefixes: tuple[str, ...]) -> str:
    norm = str(rel).replace("\\", "/").strip()
    if not norm or norm.startswith("/") or ":" in norm:
        raise LocalModelError(f"Unsafe non-relative manifest path '{rel}'.", MODEL_MANIFEST_INVALID)
    parts = [p for p in norm.split("/") if p]
    if ".." in parts or "." in parts:
        raise LocalModelError(f"Path traversal not permitted in manifest path '{rel}'.", MODEL_MANIFEST_INVALID)
    if not any(norm.startswith(pref) for pref in allowed_prefixes):
        raise LocalModelError(
            f"Manifest path '{rel}' must live under {allowed_prefixes}.",
            MODEL_MANIFEST_INVALID,
        )
    return norm


def _validate_https_url(url: str, *, allowed_hosts: tuple[str, ...]) -> str:
    s = str(url).strip()
    if not s.startswith("https://"):
        raise LocalModelError(f"Manifest download URL must use HTTPS: '{url}'.", MODEL_MANIFEST_INVALID)
    host = s[len("https://") :].split("/", 1)[0].lower()
    if host not in allowed_hosts:
        raise LocalModelError(
            f"Manifest URL host '{host}' is not in approved official hosts {allowed_hosts}.",
            MODEL_MANIFEST_INVALID,
        )
    return s


def validate_manifest_dict(data: Any) -> ModelManifest:
    """Validate untrusted JSON dict into an immutable trusted ModelManifest."""
    if not isinstance(data, dict):
        raise LocalModelError("Model manifest root must be a JSON object.", MODEL_MANIFEST_INVALID)

    for key in data:
        if key in _FORBIDDEN_UNSAFE_KEYS or key not in _ALLOWED_MANIFEST_KEYS:
            raise LocalModelError(f"Unknown or forbidden manifest field '{key}'.", MODEL_MANIFEST_INVALID)

    missing = sorted(_REQUIRED_MANIFEST_KEYS - set(data.keys()))
    if missing:
        raise LocalModelError(f"Manifest missing required fields: {missing}", MODEL_MANIFEST_INVALID)

    sv = data["schema_version"]
    if isinstance(sv, bool) or not isinstance(sv, int) or sv != MANIFEST_SCHEMA_VERSION:
        raise LocalModelError(
            f"Unsupported manifest schema_version '{sv}'; expected {MANIFEST_SCHEMA_VERSION}.",
            MODEL_MANIFEST_INVALID,
        )

    sha = str(data["sha256"]).strip().lower()
    rt_sha = str(data["runtime_archive_sha256"]).strip().lower()
    rev = str(data["revision"]).strip().lower()
    if not _SHA256_RE.match(sha) or not _SHA256_RE.match(rt_sha):
        raise LocalModelError("Manifest SHA-256 digests must be 64-character lowercase hex.", MODEL_MANIFEST_INVALID)
    if not _SAFE_REVISION_RE.match(rev):
        raise LocalModelError("Manifest model revision must be pinned as a 40-char Git commit hash.", MODEL_MANIFEST_INVALID)

    size_b = data["expected_size_bytes"]
    rt_size_b = data["runtime_archive_size_bytes"]
    if isinstance(size_b, bool) or not isinstance(size_b, int) or size_b <= 0:
        raise LocalModelError("Manifest expected_size_bytes must be a positive integer.", MODEL_MANIFEST_INVALID)
    if isinstance(rt_size_b, bool) or not isinstance(rt_size_b, int) or rt_size_b <= 0:
        raise LocalModelError("Manifest runtime_archive_size_bytes must be a positive integer.", MODEL_MANIFEST_INVALID)

    rel_model = _validate_safe_relative_subpath(data["relative_path"], allowed_prefixes=("models/",))
    rel_lic = _validate_safe_relative_subpath(data["license_path"], allowed_prefixes=("models/",))
    rel_rt = _validate_safe_relative_subpath(data["runtime_directory"], allowed_prefixes=("runtimes/",))

    dl_url = _validate_https_url(data["download_url"], allowed_hosts=("huggingface.co",))
    lic_url = _validate_https_url(data["license_url"], allowed_hosts=("huggingface.co",))
    rt_url = _validate_https_url(data["runtime_download_url"], allowed_hosts=("github.com",))

    exe_name = str(data["executable_name"]).strip()
    if "/" in exe_name or "\\" in exe_name or ".." in exe_name or not exe_name.lower().endswith(".exe"):
        raise LocalModelError(f"Invalid executable_name '{exe_name}' in manifest.", MODEL_MANIFEST_INVALID)

    return ModelManifest(
        schema_version=sv,
        model_id=str(data["model_id"]).strip(),
        display_name=str(data["display_name"]).strip(),
        repository=str(data["repository"]).strip(),
        repository_url=str(data["repository_url"]).strip(),
        revision=rev,
        filename=str(data["filename"]).strip(),
        relative_path=rel_model,
        download_url=dl_url,
        architecture=str(data["architecture"]).strip(),
        quantization=str(data["quantization"]).strip(),
        expected_size_bytes=size_b,
        sha256=sha,
        license=str(data["license"]).strip(),
        license_url=lic_url,
        license_path=rel_lic,
        runtime_id=str(data["runtime_id"]).strip(),
        runtime_version=str(data["runtime_version"]).strip(),
        runtime_release_url=str(data["runtime_release_url"]).strip(),
        runtime_archive_name=str(data["runtime_archive_name"]).strip(),
        runtime_download_url=rt_url,
        runtime_archive_size_bytes=rt_size_b,
        runtime_archive_sha256=rt_sha,
        runtime_directory=rel_rt,
        executable_name=exe_name,
        runtime_license=str(data["runtime_license"]).strip(),
        estimated_ram_mb=int(data.get("estimated_ram_mb", 720)),
        estimated_extracted_runtime_mb=int(data.get("estimated_extracted_runtime_mb", 95)),
        free_disk_reserve_mb=int(data.get("free_disk_reserve_mb", 1024)),
    )


def load_manifest(path: Path) -> ModelManifest:
    """Load and strictly validate a trusted ModelManifest JSON file."""
    if not path.is_file():
        raise LocalModelError(f"Model manifest not found: {path.name}", MODEL_MANIFEST_INVALID)
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise LocalModelError(f"Failed to parse model manifest '{path.name}': {exc}", MODEL_MANIFEST_INVALID) from exc
    return validate_manifest_dict(raw)


def save_local_receipt(path: Path, receipt: LocalAssetReceipt) -> None:
    """Persist observed local verification hashes into manifest.local.json safely."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(receipt.to_dict(), indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


def load_local_receipt(path: Path) -> LocalAssetReceipt | None:
    """Load observed local verification receipt if present and well-formed."""
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or data.get("schema_version") != MANIFEST_SCHEMA_VERSION:
            return None
        return LocalAssetReceipt(
            schema_version=int(data["schema_version"]),
            model_id=str(data["model_id"]),
            model_path=str(data["model_path"]),
            model_size_bytes=int(data["model_size_bytes"]),
            model_sha256=str(data["model_sha256"]).lower(),
            runtime_version=str(data["runtime_version"]),
            executable_path=str(data["executable_path"]),
            executable_sha256=str(data["executable_sha256"]).lower(),
            required_dlls={str(k): str(v).lower() for k, v in dict(data.get("required_dlls", {})).items()},
            verified_at=str(data.get("verified_at", "")),
            source_type=str(data.get("source_type", "verified_local")),
        )
    except (OSError, ValueError, KeyError, TypeError):
        return None
