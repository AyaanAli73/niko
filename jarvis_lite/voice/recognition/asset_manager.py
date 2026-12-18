"""Whisper Tiny & whisper.cpp integrity verification, authorized downloader, and offline importer."""

from __future__ import annotations

import os
import shutil
import stat
import urllib.error
import urllib.parse
import urllib.request
import uuid
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from jarvis_lite.brain.local_model.compatibility import check_cpu_compatibility
from jarvis_lite.brain.local_model.integrity import (
    compute_streaming_sha256,
    validate_safe_local_file,
)
from jarvis_lite.config.schema import VoiceSttConfig
from jarvis_lite.voice.recognition.errors import SttError
from jarvis_lite.voice.recognition.manifest import (
    load_speech_manifest,
    load_stt_local_receipt,
    save_stt_local_receipt,
)
from jarvis_lite.voice.recognition.models import (
    SpeechModelManifest,
    SttAssetPrepPlan,
    SttAssetVerificationReport,
    SttLocalReceipt,
    WhisperModelSpec,
)

_APPROVED_HOSTS = frozenset(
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
_APPROVED_SUFFIXES = (".cdn.hf.co", ".xethub.hf.co", ".huggingface.co", ".githubusercontent.com")
_GGML_MAGICS = frozenset({b"lmgg", b"ggml", b"ggmf", b"ggjt"})
_CHUNK_BYTES = 256 * 1024


def _is_approved_host(host: str) -> bool:
    norm = (host or "").strip().lower()
    return norm in _APPROVED_HOSTS or any(norm.endswith(s) for s in _APPROVED_SUFFIXES)


class _SafeSttRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req: Any, fp: Any, code: int, msg: str, headers: Any, newurl: str) -> Any:
        parsed = urllib.parse.urlparse(newurl)
        host = (parsed.hostname or "").lower()
        if parsed.scheme != "https" or not _is_approved_host(host):
            raise SttError("STT_DOWNLOAD_NOT_AUTHORIZED", f"Blocked redirect to untrusted host '{host or newurl}'.")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _download_https_verified(url: str, dest: Path, *, expected_size: int | None = None, expected_sha256: str | None = None) -> tuple[int, str]:
    parsed = urllib.parse.urlparse(url)
    host = (parsed.hostname or "").lower()
    if parsed.scheme != "https" or not _is_approved_host(host):
        raise SttError("STT_DOWNLOAD_NOT_AUTHORIZED", f"Untrusted download URL '{url}'.")

    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = dest.with_name(f"{dest.name}.{uuid.uuid4().hex[:8]}.part")
    opener = urllib.request.build_opener(_SafeSttRedirectHandler())
    req = urllib.request.Request(url, headers={"User-Agent": "JARVIS-Lite/0.1 (Offline Speech Asset Manager)"})
    import hashlib

    digest = hashlib.sha256()
    bytes_written = 0
    try:
        with opener.open(req, timeout=60) as resp, tmp_path.open("wb") as out_fh:
            while True:
                buf = resp.read(_CHUNK_BYTES)
                if not buf:
                    break
                out_fh.write(buf)
                digest.update(buf)
                bytes_written += len(buf)
        if expected_size is not None and bytes_written != expected_size:
            raise SttError("STT_MODEL_HASH_MISMATCH", f"Downloaded size mismatch ({bytes_written} != {expected_size} bytes).")
        actual_sha = digest.hexdigest().lower()
        if expected_sha256 and actual_sha != expected_sha256.lower():
            raise SttError("STT_MODEL_HASH_MISMATCH", f"SHA-256 mismatch: expected {expected_sha256}, got {actual_sha}.")
        os.replace(tmp_path, dest)
        return bytes_written, actual_sha
    except Exception as exc:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        if isinstance(exc, SttError):
            raise
        raise SttError("STT_PROCESSING_FAILED", f"Download failed for '{dest.name}': {exc}") from exc


def _resolve_manifest_and_spec(config: VoiceSttConfig, project_root: Path) -> tuple[SpeechModelManifest, WhisperModelSpec]:
    mpath = Path(config.manifest_path)
    if not mpath.is_absolute():
        mpath = (project_root / mpath).resolve()
    manifest = load_speech_manifest(mpath)
    mid = (config.model_id or manifest.default_model_id).strip()
    if mid not in manifest.models:
        raise SttError("STT_ASSETS_MISSING", f"Model ID '{mid}' not present in speech manifest.")
    return manifest, manifest.models[mid]


def validate_ggml_model_header(path: Path) -> tuple[bool, str | None]:
    """Verify GGML speech model binary header without parsing tensor weights."""
    try:
        with path.open("rb") as fh:
            hdr = fh.read(4)
    except OSError as exc:
        return False, f"Unable to read model header: {exc}"
    if len(hdr) < 4 or hdr not in _GGML_MAGICS:
        return False, f"Unexpected GGML binary magic header {hdr!r}."
    return True, None


def verify_stt_assets(
    *,
    config: VoiceSttConfig,
    project_root: Path,
    deep_hash_verify: bool = True,
) -> SttAssetVerificationReport:
    """Verify installed Whisper Tiny model and whisper-cli.exe runtime without loading models."""
    manifest, spec = _resolve_manifest_and_spec(config, project_root)
    models_root = (project_root / "models" / "stt").resolve()
    rt_root = (project_root / manifest.runtime.runtime_directory).resolve()

    model_rel = Path(config.model_path)
    model_path = model_rel.resolve() if model_rel.is_absolute() else (project_root / spec.relative_path).resolve()
    # Validate model resides safely inside models/stt/
    ok_safe_m, m_err = validate_safe_local_file(model_path, approved_dir=models_root)
    if not ok_safe_m:
        return SttAssetVerificationReport(
            verified=False,
            model_verified=False,
            runtime_verified=False,
            model_path=str(model_path),
            executable_path=None,
            error_code="STT_ASSETS_MISSING",
            message=m_err or "Whisper Tiny model file not present.",
            missing_files=(spec.filename,),
        )

    st_m = model_path.stat()
    if st_m.st_size != spec.expected_size_bytes:
        return SttAssetVerificationReport(
            verified=False,
            model_verified=False,
            runtime_verified=False,
            model_path=str(model_path),
            executable_path=None,
            error_code="STT_MODEL_HASH_MISMATCH",
            message=f"Model size mismatch: {st_m.st_size} != {spec.expected_size_bytes} bytes.",
        )

    hdr_ok, hdr_err = validate_ggml_model_header(model_path)
    if not hdr_ok:
        return SttAssetVerificationReport(
            verified=False,
            model_verified=False,
            runtime_verified=False,
            model_path=str(model_path),
            executable_path=None,
            error_code="STT_MODEL_FORMAT_INVALID",
            message=hdr_err or "Invalid GGML speech model format.",
        )

    if deep_hash_verify:
        actual_sha = compute_streaming_sha256(model_path)
        if actual_sha != spec.expected_sha256:
            return SttAssetVerificationReport(
                verified=False,
                model_verified=False,
                runtime_verified=False,
                model_path=str(model_path),
                executable_path=None,
                error_code="STT_MODEL_HASH_MISMATCH",
                message=f"Model SHA-256 mismatch: expected {spec.expected_sha256[:16]}..., got {actual_sha[:16]}....",
            )

    # Verify runtime executable and DLLs
    exe_path = (
        Path(config.executable_path).resolve()
        if config.executable_path.strip()
        else (rt_root / manifest.runtime.executable_name).resolve()
    )
    ok_safe_rt, rt_err = validate_safe_local_file(exe_path, approved_dir=rt_root)
    if not ok_safe_rt:
        return SttAssetVerificationReport(
            verified=False,
            model_verified=True,
            runtime_verified=False,
            model_path=str(model_path),
            executable_path=str(exe_path),
            error_code="STT_RUNTIME_MISSING",
            message=rt_err or f"Native runtime executable '{manifest.runtime.executable_name}' missing.",
            missing_files=(manifest.runtime.executable_name,),
        )

    # Check local receipt if present so DLL tampering is caught cleanly
    rec_path = (project_root / config.local_receipt_path).resolve()
    receipt = load_stt_local_receipt(rec_path)
    dlls = sorted(p for p in rt_root.glob("*.dll") if p.is_file())
    if receipt is not None and deep_hash_verify:
        if receipt.executable_digest != compute_streaming_sha256(exe_path):
            return SttAssetVerificationReport(
                verified=False,
                model_verified=True,
                runtime_verified=False,
                model_path=str(model_path),
                executable_path=str(exe_path),
                error_code="STT_MODEL_HASH_MISMATCH",
                message="whisper-cli.exe digest does not match verified installation receipt.",
                receipt_present=True,
            )
        for dll_name, expected_dll_sha in receipt.required_runtime_files.items():
            cand = rt_root / dll_name
            ok_dll, dll_err = validate_safe_local_file(cand, approved_dir=rt_root)
            if not ok_dll:
                return SttAssetVerificationReport(
                    verified=False,
                    model_verified=True,
                    runtime_verified=False,
                    model_path=str(model_path),
                    executable_path=str(exe_path),
                    error_code="STT_RUNTIME_DLL_MISSING",
                    message=dll_err or f"Required runtime DLL missing: {dll_name}",
                    missing_files=(dll_name,),
                    receipt_present=True,
                )
            if compute_streaming_sha256(cand) != expected_dll_sha:
                return SttAssetVerificationReport(
                    verified=False,
                    model_verified=True,
                    runtime_verified=False,
                    model_path=str(model_path),
                    executable_path=str(exe_path),
                    error_code="STT_MODEL_HASH_MISMATCH",
                    message=f"Runtime DLL '{dll_name}' failed integrity verification against local receipt.",
                    receipt_present=True,
                )

    return SttAssetVerificationReport(
        verified=True,
        model_verified=True,
        runtime_verified=True,
        model_path=str(model_path),
        executable_path=str(exe_path),
        error_code=None,
        message=f"Verified multilingual Whisper Tiny ({spec.filename}) and whisper.cpp ({manifest.runtime.runtime_release}).",
        dll_count=len(dlls),
        receipt_present=receipt is not None,
    )


def plan_stt_asset_preparation(*, config: VoiceSttConfig, project_root: Path) -> SttAssetPrepPlan:
    """Read-only asset, storage, and CPU preflight before any network/disk modification."""
    manifest, spec = _resolve_manifest_and_spec(config, project_root)
    report = verify_stt_assets(config=config, project_root=project_root, deep_hash_verify=False)
    lic_path = (project_root / spec.license_path).resolve()
    lic_ok = lic_path.exists()

    missing: list[str] = []
    dl_bytes = 0
    inst_bytes = 0
    if not report.model_verified:
        missing.append(spec.filename)
        dl_bytes += spec.expected_size_bytes
        inst_bytes += spec.expected_size_bytes
    if not report.runtime_verified:
        missing.append(manifest.runtime.runtime_archive_name)
        dl_bytes += manifest.runtime.runtime_archive_size_bytes
        inst_bytes += manifest.runtime.estimated_extracted_runtime_mb * 1024 * 1024
    if not lic_ok:
        missing.append(spec.license_path)

    peak_bytes = dl_bytes + inst_bytes
    reserve_bytes = manifest.runtime.free_disk_reserve_mb * 1024 * 1024
    usage = shutil.disk_usage(project_root)
    free_bytes = int(usage.free)
    storage_ok = (free_bytes - peak_bytes) >= reserve_bytes

    cpu_rep = check_cpu_compatibility(project_root=project_root, gpu_layers=0)
    feats: list[str] = []
    if cpu_rep.sse42_supported:
        feats.append("SSE4.2")
    if cpu_rep.avx_supported:
        feats.append("AVX")
    if cpu_rep.avx2_supported:
        feats.append("AVX2")

    reasons: list[str] = list(cpu_rep.issues)
    if not storage_ok:
        reasons.append("Insufficient free disk space beyond configured safety reserve.")

    return SttAssetPrepPlan(
        model_id=spec.model_id,
        model_already_verified=report.model_verified,
        runtime_already_verified=report.runtime_verified,
        license_present=lic_ok,
        missing_assets=tuple(missing),
        expected_download_bytes=dl_bytes,
        expected_installed_bytes=inst_bytes,
        peak_temp_bytes=peak_bytes,
        free_disk_bytes=free_bytes,
        free_disk_reserve_bytes=reserve_bytes,
        storage_sufficient=storage_ok,
        cpu_compatible=cpu_rep.compatible,
        cpu_features=tuple(feats),
        reasons=tuple(reasons),
    )


def _extract_safe_zip(zip_path: Path, dest_dir: Path) -> None:
    dest_resolved = dest_dir.resolve()
    dest_resolved.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_path, "r") as zf:
        for info in zf.infolist():
            mode = (info.external_attr >> 16) & 0xFFFF
            if stat.S_ISLNK(mode):
                raise SttError("STT_UNSAFE_PATH", f"Blocked symlink archive entry '{info.filename}'.")
            parts = Path(info.filename).parts
            if not parts or Path(info.filename).is_absolute() or ".." in parts:
                raise SttError("STT_UNSAFE_PATH", f"Blocked unsafe archive path '{info.filename}'.")
            # Flatten nested directory prefixes while preserving safe bin/DLL filenames
            target = (dest_resolved / Path(info.filename).name).resolve() if not info.is_dir() else None
            if info.is_dir():
                continue
            assert target is not None
            if not target.is_relative_to(dest_resolved):
                raise SttError("STT_UNSAFE_PATH", f"Archive member escapes runtime dir: {info.filename}")
            with zf.open(info, "r") as src_fh, target.open("wb") as out_fh:
                shutil.copyfileobj(src_fh, out_fh)


def _record_verified_receipt(
    *,
    config: VoiceSttConfig,
    project_root: Path,
    manifest: SpeechModelManifest,
    spec: WhisperModelSpec,
    model_path: Path,
    rt_root: Path,
    source_type: str,
) -> SttLocalReceipt:
    model_sha = compute_streaming_sha256(model_path)
    exe_path = (rt_root / manifest.runtime.executable_name).resolve()
    exe_sha = compute_streaming_sha256(exe_path)
    dlls = {p.name: compute_streaming_sha256(p) for p in sorted(rt_root.glob("*.dll")) if p.is_file()}
    receipt = SttLocalReceipt(
        schema_version=1,
        model_id=spec.model_id,
        model_path=spec.relative_path,
        model_size_bytes=model_path.stat().st_size,
        model_sha256=model_sha,
        runtime_release=manifest.runtime.runtime_release,
        runtime_archive_digest=manifest.runtime.runtime_archive_sha256,
        executable_path=f"{manifest.runtime.runtime_directory}/{manifest.runtime.executable_name}",
        executable_digest=exe_sha,
        required_runtime_files=dlls,
        verified_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        source_type=source_type,
    )
    save_stt_local_receipt((project_root / config.local_receipt_path).resolve(), receipt)
    return receipt


def download_and_install_stt_assets(
    *,
    config: VoiceSttConfig,
    project_root: Path,
    download_authorized: bool = False,
) -> SttAssetVerificationReport:
    """Explicitly authorized download and streaming SHA-256 verification of Whisper Tiny + whisper.cpp."""
    if not download_authorized:
        raise SttError(
            "STT_DOWNLOAD_NOT_AUTHORIZED",
            "Speech model download requires explicit user authorization (--download / download_authorized=True).",
        )
    plan = plan_stt_asset_preparation(config=config, project_root=project_root)
    if not plan.storage_sufficient or not plan.cpu_compatible:
        raise SttError("STT_RESOURCE_BLOCKED", "; ".join(plan.reasons) or "Preflight storage or CPU check failed.")

    manifest, spec = _resolve_manifest_and_spec(config, project_root)
    model_path = (project_root / spec.relative_path).resolve()
    rt_root = (project_root / manifest.runtime.runtime_directory).resolve()
    lic_path = (project_root / spec.license_path).resolve()

    if not plan.model_already_verified:
        _download_https_verified(
            spec.download_url,
            model_path,
            expected_size=spec.expected_size_bytes,
            expected_sha256=spec.expected_sha256,
        )

    if not plan.runtime_already_verified:
        tmp_zip = rt_root.parent / f".tmp_{manifest.runtime.runtime_archive_name}"
        try:
            _download_https_verified(
                manifest.runtime.runtime_download_url,
                tmp_zip,
                expected_size=manifest.runtime.runtime_archive_size_bytes,
                expected_sha256=manifest.runtime.runtime_archive_sha256,
            )
            _extract_safe_zip(tmp_zip, rt_root)
        finally:
            if tmp_zip.exists():
                try:
                    tmp_zip.unlink()
                except OSError:
                    pass

    if not lic_path.exists():
        _download_https_verified(spec.license_url, lic_path)

    _record_verified_receipt(
        config=config,
        project_root=project_root,
        manifest=manifest,
        spec=spec,
        model_path=model_path,
        rt_root=rt_root,
        source_type="authorized_download",
    )
    return verify_stt_assets(config=config, project_root=project_root, deep_hash_verify=True)


def import_offline_stt_assets(
    *,
    config: VoiceSttConfig,
    project_root: Path,
    model_source: Path | None = None,
    runtime_zip_source: Path | None = None,
) -> SttAssetVerificationReport:
    """Import already-downloaded local Whisper model/runtime archive after strict hash check."""
    manifest, spec = _resolve_manifest_and_spec(config, project_root)
    model_dest = (project_root / spec.relative_path).resolve()
    rt_root = (project_root / manifest.runtime.runtime_directory).resolve()

    if model_source is not None:
        src = model_source.resolve()
        if not src.exists() or src.is_symlink():
            raise SttError("STT_UNSAFE_PATH", "Offline model source missing or symlink.")
        if compute_streaming_sha256(src) != spec.expected_sha256:
            raise SttError("STT_MODEL_HASH_MISMATCH", f"Offline model '{src.name}' failed SHA-256 verification.")
        model_dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, model_dest)

    if runtime_zip_source is not None:
        zsrc = runtime_zip_source.resolve()
        if not zsrc.exists() or zsrc.is_symlink():
            raise SttError("STT_UNSAFE_PATH", "Offline runtime archive missing or symlink.")
        if compute_streaming_sha256(zsrc) != manifest.runtime.runtime_archive_sha256:
            raise SttError("STT_MODEL_HASH_MISMATCH", f"Offline runtime '{zsrc.name}' failed SHA-256 verification.")
        _extract_safe_zip(zsrc, rt_root)

    if model_dest.exists() and (rt_root / manifest.runtime.executable_name).exists():
        _record_verified_receipt(
            config=config,
            project_root=project_root,
            manifest=manifest,
            spec=spec,
            model_path=model_dest,
            rt_root=rt_root,
            source_type="offline_import",
        )
    return verify_stt_assets(config=config, project_root=project_root, deep_hash_verify=True)
