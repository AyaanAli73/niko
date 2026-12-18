"""Safe asset storage preflight, authorized HTTPS downloader, ZIP validator, and offline import."""

from __future__ import annotations

import hashlib
import shutil
import stat
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
import zipfile
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from jarvis_lite.brain.local_model.errors import (
    MODEL_DOWNLOAD_NOT_AUTHORIZED,
    MODEL_HASH_MISMATCH,
    MODEL_INSUFFICIENT_DISK_SPACE,
    MODEL_INVALID_DOWNLOAD_SOURCE,
    MODEL_UNSAFE_ARCHIVE_ENTRY,
    LocalModelError,
)
from jarvis_lite.brain.local_model.integrity import (
    compute_streaming_sha256,
    validate_gguf_header,
    verify_all_assets,
)
from jarvis_lite.brain.local_model.manifest import save_local_receipt
from jarvis_lite.brain.local_model.models import LocalAssetReceipt, ModelManifest

_APPROVED_DOWNLOAD_HOSTS = frozenset(
    {
        "huggingface.co",
        "cdn-lfs.huggingface.co",
        "cdn-lfs-us-1.huggingface.co",
        "cdn-lfs.hf.co",
        "cdn-lfs-us-1.hf.co",
        "cas-bridge.xethub.hf.co",
        "github.com",
        "objects.githubusercontent.com",
        "release-assets.githubusercontent.com",
    }
)
_APPROVED_DOWNLOAD_SUFFIXES = (
    ".cdn.hf.co",
    ".xethub.hf.co",
    ".huggingface.co",
    ".githubusercontent.com",
)
_CHUNK_BYTES = 256 * 1024  # 256 KiB


def _is_approved_download_host(host: str) -> bool:
    norm = (host or "").strip().lower()
    if norm in _APPROVED_DOWNLOAD_HOSTS:
        return True
    return any(norm.endswith(suf) for suf in _APPROVED_DOWNLOAD_SUFFIXES)


@dataclass(frozen=True)
class AssetPreparationPlan:
    model_id: str
    model_already_verified: bool
    runtime_already_verified: bool
    license_present: bool
    missing_assets: tuple[str, ...]
    expected_download_bytes: int
    expected_installed_bytes: int
    peak_temp_bytes: int
    free_disk_bytes: int
    free_disk_reserve_bytes: int
    storage_sufficient: bool
    reasons: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["missing_assets"] = list(self.missing_assets)
        d["reasons"] = list(self.reasons)
        return d


class _SafeRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Allow HTTPS redirects solely toward approved asset-delivery CDN hosts."""

    def redirect_request(self, req: Any, fp: Any, code: int, msg: str, headers: Any, newurl: str) -> Any:
        parsed = urllib.parse.urlparse(newurl)
        host = (parsed.hostname or "").lower()
        if parsed.scheme != "https" or not _is_approved_download_host(host):
            raise LocalModelError(
                f"Blocked redirect to untrusted host '{host or newurl}'.",
                MODEL_INVALID_DOWNLOAD_SOURCE,
            )
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def build_asset_plan(
    *,
    project_root: Path,
    manifest: ModelManifest,
) -> AssetPreparationPlan:
    """Inspect existing local assets and disk free space cleanly without network I/O."""
    ver = verify_all_assets(project_root=project_root, manifest=manifest)
    missing: list[str] = []
    dl_bytes = 0
    installed_bytes = 0

    if not ver.model_verified:
        missing.append(manifest.filename)
        dl_bytes += manifest.expected_size_bytes
        installed_bytes += manifest.expected_size_bytes
    if not ver.runtime_verified:
        missing.append(manifest.runtime_archive_name)
        dl_bytes += manifest.runtime_archive_size_bytes
        installed_bytes += manifest.estimated_extracted_runtime_mb * 1024 * 1024
    if not ver.license_present:
        missing.append(Path(manifest.license_path).name)
        dl_bytes += 16384
        installed_bytes += 16384

    # Peak = existing needed downloads + archive + extracted runtime before optional archive cleanup
    peak_bytes = dl_bytes + (
        manifest.estimated_extracted_runtime_mb * 1024 * 1024 if not ver.runtime_verified else 0
    )
    reserve_bytes = manifest.free_disk_reserve_mb * 1024 * 1024
    free_bytes = int(shutil.disk_usage(project_root).free)
    sufficient = free_bytes >= (peak_bytes + reserve_bytes)

    reasons: list[str] = []
    if not sufficient:
        reasons.append(
            f"Free disk ({free_bytes // (1024 * 1024)} MiB) is below required peak + reserve ({(peak_bytes + reserve_bytes) // (1024 * 1024)} MiB)."
        )

    return AssetPreparationPlan(
        model_id=manifest.model_id,
        model_already_verified=ver.model_verified,
        runtime_already_verified=ver.runtime_verified,
        license_present=ver.license_present,
        missing_assets=tuple(missing),
        expected_download_bytes=dl_bytes,
        expected_installed_bytes=installed_bytes,
        peak_temp_bytes=peak_bytes,
        free_disk_bytes=free_bytes,
        free_disk_reserve_bytes=reserve_bytes,
        storage_sufficient=sufficient,
        reasons=tuple(reasons),
    )


def download_verified_file(
    url: str,
    dest_path: Path,
    *,
    expected_size_bytes: int | None,
    expected_sha256: str | None,
    max_bytes: int,
    timeout_seconds: float = 300.0,
    cancellation_token: threading.Event | None = None,
) -> tuple[int, str]:
    """Download an approved HTTPS asset to an owned .part file, verify hash/size, then publish."""
    parsed = urllib.parse.urlparse(url)
    host = (parsed.hostname or "").lower()
    if parsed.scheme != "https" or not _is_approved_download_host(host):
        raise LocalModelError(f"Unapproved download URL source: '{url}'.", MODEL_INVALID_DOWNLOAD_SOURCE)

    dest_path.parent.mkdir(parents=True, exist_ok=True)
    part_path = dest_path.with_name(f"{dest_path.name}.{uuid.uuid4().hex[:8]}.part")
    opener = urllib.request.build_opener(_SafeRedirectHandler())
    req = urllib.request.Request(url, headers={"User-Agent": "JARVIS-Lite/0.5"})
    deadline = time.monotonic() + max(5.0, timeout_seconds)
    hasher = hashlib.sha256()
    total = 0

    try:
        with opener.open(req, timeout=30.0) as resp, part_path.open("wb") as out_fh:
            cl = resp.headers.get("Content-Length")
            if cl and cl.isdigit():
                cl_int = int(cl)
                if cl_int > max_bytes or (expected_size_bytes is not None and cl_int != expected_size_bytes):
                    raise LocalModelError(
                        f"Remote asset size mismatch (Content-Length={cl_int}).",
                        MODEL_HASH_MISMATCH,
                    )
            while True:
                if cancellation_token is not None and cancellation_token.is_set():
                    raise LocalModelError("Download cancelled by user.", "MODEL_CANCELLED")
                if time.monotonic() > deadline:
                    raise LocalModelError("Download timed out before completion.", "MODEL_STARTUP_TIMEOUT")
                chunk = resp.read(_CHUNK_BYTES)
                if not chunk:
                    break
                total += len(chunk)
                if total > max_bytes:
                    raise LocalModelError("Download exceeded maximum allowed byte limit.", MODEL_HASH_MISMATCH)
                hasher.update(chunk)
                out_fh.write(chunk)

        if expected_size_bytes is not None and total != expected_size_bytes:
            raise LocalModelError(
                f"Downloaded byte count {total} does not match expected {expected_size_bytes}.",
                MODEL_HASH_MISMATCH,
            )
        digest = hasher.hexdigest().lower()
        if expected_sha256 is not None and digest != expected_sha256.lower():
            raise LocalModelError(
                f"Downloaded SHA-256 {digest} does not match trusted manifest {expected_sha256}.",
                MODEL_HASH_MISMATCH,
            )
        part_path.replace(dest_path)
        return total, digest
    except Exception:
        if part_path.exists():
            try:
                part_path.unlink()
            except OSError:
                pass
        raise


def safe_extract_runtime_zip(
    archive_path: Path,
    dest_dir: Path,
    *,
    max_expanded_bytes: int = 350 * 1024 * 1024,
) -> tuple[str, ...]:
    """Safely extract runtime archive blocking traversal, absolute paths, symlinks, and zip bombs."""
    if not archive_path.is_file():
        raise LocalModelError(f"Runtime archive not found: {archive_path}", MODEL_UNSAFE_ARCHIVE_ENTRY)

    dest_resolved = dest_dir.resolve()
    dest_resolved.mkdir(parents=True, exist_ok=True)
    extracted: list[str] = []
    total_expanded = 0

    with zipfile.ZipFile(archive_path, "r") as zf:
        for info in zf.infolist():
            member = info.filename.replace("\\", "/")
            if not member or member.startswith("/") or ":" in member:
                raise LocalModelError(f"Blocked unsafe archive path '{info.filename}'.", MODEL_UNSAFE_ARCHIVE_ENTRY)
            parts = [p for p in member.split("/") if p]
            if ".." in parts:
                raise LocalModelError(f"Blocked traversal entry '{info.filename}'.", MODEL_UNSAFE_ARCHIVE_ENTRY)

            # Check Unix symlink external attributes
            unix_mode = (info.external_attr >> 16) & 0xFFFF
            if unix_mode and stat.S_ISLNK(unix_mode):
                raise LocalModelError(f"Blocked symlink entry in runtime archive: '{info.filename}'.", MODEL_UNSAFE_ARCHIVE_ENTRY)

            if info.is_dir():
                continue

            total_expanded += int(info.file_size)
            if total_expanded > max_expanded_bytes:
                raise LocalModelError("Runtime archive expanded size exceeds safety budget.", MODEL_UNSAFE_ARCHIVE_ENTRY)

            # Flatten single top-level directory if llama.cpp archive wraps files in a root folder, preserving subpaths safely
            rel_parts = parts[1:] if (len(parts) > 1 and ("llama" in parts[0].lower() or "build" in parts[0].lower())) else parts
            target = (dest_resolved / Path(*rel_parts)).resolve()
            if not target.is_relative_to(dest_resolved):
                raise LocalModelError(f"Archive target '{target}' escapes runtime root.", MODEL_UNSAFE_ARCHIVE_ENTRY)

            target.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(info, "r") as src_fh, target.open("wb") as dst_fh:
                shutil.copyfileobj(src_fh, dst_fh, length=_CHUNK_BYTES)
            extracted.append(str(Path(*rel_parts)))

    return tuple(extracted)


def prepare_and_install_assets(
    *,
    project_root: Path,
    manifest: ModelManifest,
    download_authorized: bool = False,
    offline_model_source: Path | None = None,
    offline_runtime_zip: Path | None = None,
    keep_archive: bool = False,
    cancellation_token: threading.Event | None = None,
) -> AssetPreparationPlan:
    """Verify, offline-import, or explicitly-authorized-download required model and runtime files."""
    plan = build_asset_plan(project_root=project_root, manifest=manifest)
    if not plan.storage_sufficient and plan.missing_assets:
        raise LocalModelError("; ".join(plan.reasons) or "Insufficient disk space.", MODEL_INSUFFICIENT_DISK_SPACE)

    model_dest = project_root / manifest.relative_path
    lic_dest = project_root / manifest.license_path
    rt_dir = project_root / manifest.runtime_directory

    # 1. Offline import path if supplied
    if offline_model_source is not None and not plan.model_already_verified:
        if not offline_model_source.is_file():
            raise LocalModelError(f"Offline model source not found: {offline_model_source}", MODEL_HASH_MISMATCH)
        actual_sha = compute_streaming_sha256(offline_model_source)
        gguf_ok, _v, gguf_err = validate_gguf_header(offline_model_source)
        if not gguf_ok:
            raise LocalModelError(gguf_err or "Invalid GGUF file.", MODEL_HASH_MISMATCH)
        if offline_model_source.stat().st_size != manifest.expected_size_bytes or actual_sha != manifest.sha256:
            raise LocalModelError("Offline model size or SHA-256 does not match manifest.", MODEL_HASH_MISMATCH)
        model_dest.parent.mkdir(parents=True, exist_ok=True)
        part = model_dest.with_name(f"{model_dest.name}.import.part")
        shutil.copyfile(offline_model_source, part)
        part.replace(model_dest)

    if offline_runtime_zip is not None and not plan.runtime_already_verified:
        if not offline_runtime_zip.is_file():
            raise LocalModelError(f"Offline runtime ZIP not found: {offline_runtime_zip}", MODEL_HASH_MISMATCH)
        if compute_streaming_sha256(offline_runtime_zip) != manifest.runtime_archive_sha256:
            raise LocalModelError("Offline runtime ZIP SHA-256 mismatch.", MODEL_HASH_MISMATCH)
        safe_extract_runtime_zip(offline_runtime_zip, rt_dir)

    # Refresh after offline import
    plan = build_asset_plan(project_root=project_root, manifest=manifest)
    if plan.missing_assets:
        if not download_authorized:
            raise LocalModelError(
                f"Assets missing ({', '.join(plan.missing_assets)}). Explicit --download authorization or --offline-import is required.",
                MODEL_DOWNLOAD_NOT_AUTHORIZED,
            )

        cache_dl_dir = project_root / "data" / "cache" / "downloads"
        if not plan.license_present:
            download_verified_file(
                manifest.license_url,
                lic_dest,
                expected_size_bytes=None,
                expected_sha256=None,
                max_bytes=1024 * 1024,
                timeout_seconds=60.0,
                cancellation_token=cancellation_token,
            )

        if not plan.model_already_verified:
            download_verified_file(
                manifest.download_url,
                model_dest,
                expected_size_bytes=manifest.expected_size_bytes,
                expected_sha256=manifest.sha256,
                max_bytes=manifest.expected_size_bytes + 1024,
                timeout_seconds=1800.0,
                cancellation_token=cancellation_token,
            )

        if not plan.runtime_already_verified:
            zip_dest = cache_dl_dir / manifest.runtime_archive_name
            download_verified_file(
                manifest.runtime_download_url,
                zip_dest,
                expected_size_bytes=manifest.runtime_archive_size_bytes,
                expected_sha256=manifest.runtime_archive_sha256,
                max_bytes=manifest.runtime_archive_size_bytes + 1024,
                timeout_seconds=600.0,
                cancellation_token=cancellation_token,
            )
            safe_extract_runtime_zip(zip_dest, rt_dir)
            if not keep_archive and zip_dest.is_file():
                zip_dest.unlink()

    # Final verification & write local receipt
    ver = verify_all_assets(project_root=project_root, manifest=manifest)
    if ver.all_verified and ver.executable_path and ver.executable_sha256:
        dll_hashes = {
            dll: compute_streaming_sha256(rt_dir / dll)
            for dll in ver.dll_files
            if (rt_dir / dll).is_file()
        }
        receipt = LocalAssetReceipt(
            schema_version=1,
            model_id=manifest.model_id,
            model_path=manifest.relative_path,
            model_size_bytes=ver.model_size_bytes or manifest.expected_size_bytes,
            model_sha256=ver.model_sha256 or manifest.sha256,
            runtime_version=manifest.runtime_version,
            executable_path=str(Path(manifest.runtime_directory) / Path(ver.executable_path).name).replace("\\", "/"),
            executable_sha256=ver.executable_sha256,
            required_dlls=dll_hashes,
            source_type="authorized_download" if download_authorized else "verified_local",
        )
        save_local_receipt(project_root / "models" / "manifest.local.json", receipt)

    return build_asset_plan(project_root=project_root, manifest=manifest)
