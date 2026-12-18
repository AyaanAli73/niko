"""Streaming SHA-256 integrity, GGUF header, reparse-guard, and runtime validation."""

from __future__ import annotations

import hashlib
import os
import stat
import struct
from pathlib import Path

from jarvis_lite.brain.local_model.errors import (
    MODEL_ASSET_MISSING,
    MODEL_FORMAT_UNSUPPORTED,
    MODEL_HASH_MISMATCH,
    MODEL_RUNTIME_DLL_MISSING,
    MODEL_RUNTIME_MISSING,
    LocalModelError,
)
from jarvis_lite.brain.local_model.models import (
    AssetVerificationReport,
    LocalAssetReceipt,
    ModelManifest,
)
from jarvis_lite.tools.file_control.reparse_guard import inspect_path_reparse_state

_CHUNK_BYTES = 1024 * 1024  # 1 MiB streaming buffer
_GGUF_MAGIC = b"GGUF"
_SUPPORTED_GGUF_VERSIONS = frozenset({2, 3})


def compute_streaming_sha256(path: Path) -> str:
    """Compute SHA-256 digest cleanly using bounded 1 MiB chunks."""
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        while True:
            buf = fh.read(_CHUNK_BYTES)
            if not buf:
                break
            digest.update(buf)
    return digest.hexdigest().lower()


def validate_gguf_header(path: Path) -> tuple[bool, int | None, str | None]:
    """Verify binary GGUF magic header ('GGUF') and supported format version (2 or 3)."""
    try:
        with path.open("rb") as fh:
            hdr = fh.read(8)
    except OSError as exc:
        return False, None, f"Could not read GGUF header: {exc}"
    if len(hdr) < 8 or hdr[:4] != _GGUF_MAGIC:
        return False, None, "Invalid GGUF magic header (expected b'GGUF')."
    version = struct.unpack("<I", hdr[4:8])[0]
    if version not in _SUPPORTED_GGUF_VERSIONS:
        return False, version, f"Unsupported GGUF format version {version}."
    return True, version, None


def validate_safe_local_file(
    candidate: Path,
    *,
    approved_dir: Path,
    disallow_partial_suffix: bool = True,
) -> tuple[bool, str | None]:
    """Verify ordinary regular file inside approved_dir with zero symlink or reparse traversal."""
    if disallow_partial_suffix and candidate.name.lower().endswith((".part", ".tmp", ".download")):
        return False, f"Incomplete download artifact '{candidate.name}' is not loadable."

    try:
        app_resolved = approved_dir.resolve()
        # Ensure parent chain contains no reparse points or junctions
        cur = candidate.parent
        while cur != cur.parent:
            if cur.exists():
                cur_safety = inspect_path_reparse_state(cur)
                if cur_safety.is_reparse_or_symlink or cur_safety.is_cloud_placeholder or cur_safety.error:
                    return False, cur_safety.error or "Parent directory contains unsafe reparse point or cloud placeholder."
            if cur.resolve() == app_resolved:
                break
            cur = cur.parent
        cand_resolved = candidate.resolve()
        if not cand_resolved.is_relative_to(app_resolved):
            return False, f"Asset '{candidate}' escapes approved directory '{approved_dir}'."
    except OSError as exc:
        return False, f"Asset path validation failed: {exc}"

    safety = inspect_path_reparse_state(candidate)
    if not safety.exists:
        return False, f"Asset not found: {candidate.name}"
    if safety.is_reparse_or_symlink or safety.is_cloud_placeholder or safety.error:
        return False, safety.error or "Unsafe reparse point, cloud placeholder, or link detected."
    try:
        st = os.lstat(candidate)
    except OSError as exc:
        return False, f"Failed to stat asset: {exc}"
    if not stat.S_ISREG(st.st_mode):
        return False, f"Asset '{candidate.name}' is not an ordinary regular file."
    return True, None


def verify_model_file(
    model_path: Path,
    manifest: ModelManifest,
    *,
    approved_models_dir: Path,
) -> tuple[bool, int | None, str | None, str | None, str | None]:
    """Run full model validation: path safety, size, GGUF header, and streaming SHA-256."""
    safe_ok, safe_err = validate_safe_local_file(model_path, approved_dir=approved_models_dir)
    if not safe_ok:
        return False, None, None, MODEL_ASSET_MISSING, safe_err

    try:
        actual_size = int(os.lstat(model_path).st_size)
    except OSError as exc:
        return False, None, None, MODEL_ASSET_MISSING, str(exc)

    if actual_size != manifest.expected_size_bytes:
        return (
            False,
            actual_size,
            None,
            MODEL_HASH_MISMATCH,
            f"Model size mismatch: expected {manifest.expected_size_bytes} bytes, got {actual_size}.",
        )

    gguf_ok, _ver, gguf_err = validate_gguf_header(model_path)
    if not gguf_ok:
        return False, actual_size, None, MODEL_FORMAT_UNSUPPORTED, gguf_err

    actual_sha = compute_streaming_sha256(model_path)
    if actual_sha != manifest.sha256:
        return (
            False,
            actual_size,
            actual_sha,
            MODEL_HASH_MISMATCH,
            f"Model SHA-256 mismatch: expected {manifest.sha256}, got {actual_sha}.",
        )
    return True, actual_size, actual_sha, None, None


def verify_all_assets(
    *,
    project_root: Path,
    manifest: ModelManifest,
    receipt: LocalAssetReceipt | None = None,
    model_path_override: Path | None = None,
    runtime_dir_override: Path | None = None,
    executable_override: Path | None = None,
) -> AssetVerificationReport:
    """Verify both GGUF model asset and local llama.cpp runtime binaries & license."""
    issues: list[str] = []
    err_code: str | None = None

    models_dir = (project_root / "models").resolve()
    runtimes_dir = (project_root / "runtimes").resolve()

    model_path = (model_path_override or (project_root / manifest.relative_path))
    m_ok, m_size, m_sha, m_code, m_err = verify_model_file(
        model_path,
        manifest,
        approved_models_dir=models_dir,
    )
    m_present = m_size is not None or model_path.exists()
    if not m_ok:
        err_code = m_code or MODEL_ASSET_MISSING
        if m_err:
            issues.append(m_err)

    lic_path = project_root / manifest.license_path
    lic_ok = lic_path.is_file()
    if not lic_ok:
        issues.append(f"Model license file missing at '{manifest.license_path}'.")

    rt_dir = runtime_dir_override or (project_root / manifest.runtime_directory)
    exe_path = executable_override or (rt_dir / manifest.executable_name)
    rt_present = False
    rt_verified = False
    exe_sha: str | None = None
    dll_names: list[str] = []

    if rt_dir.exists():
        safe_exe, exe_err = validate_safe_local_file(exe_path, approved_dir=runtimes_dir)
        if safe_exe:
            rt_present = True
            exe_sha = compute_streaming_sha256(exe_path)
            dlls = sorted(p for p in rt_dir.glob("*.dll") if p.is_file())
            dll_names = [d.name for d in dlls]
            # Verify llama.dll or ggml*.dll if DLLs exist, or check receipt digest if recorded
            dll_mismatch = False
            if receipt is not None:
                if receipt.executable_sha256 and receipt.executable_sha256 != exe_sha:
                    dll_mismatch = True
                    issues.append("Runtime executable SHA-256 differs from recorded local receipt.")
                for req_dll, req_sha in receipt.required_dlls.items():
                    dll_file = rt_dir / req_dll
                    if not dll_file.is_file():
                        dll_mismatch = True
                        err_code = err_code or MODEL_RUNTIME_DLL_MISSING
                        issues.append(f"Missing runtime DLL '{req_dll}'.")
                    elif req_sha and compute_streaming_sha256(dll_file) != req_sha:
                        dll_mismatch = True
                        err_code = err_code or MODEL_HASH_MISMATCH
                        issues.append(f"Runtime DLL SHA-256 mismatch for '{req_dll}'.")
            # For packaged llama.cpp Windows CPU builds, llama.dll & ggml.dll should exist next to llama-server.exe unless statically linked
            if dlls and not any("llama" in n.lower() or "ggml" in n.lower() for n in dll_names):
                dll_mismatch = True
                err_code = err_code or MODEL_RUNTIME_DLL_MISSING
                issues.append("Expected ggml/llama runtime DLLs not found alongside executable.")
            if not dll_mismatch:
                rt_verified = True
        else:
            err_code = err_code or MODEL_RUNTIME_MISSING
            issues.append(exe_err or f"Runtime executable missing: {manifest.executable_name}")
    else:
        err_code = err_code or MODEL_RUNTIME_MISSING
        issues.append(f"Runtime directory missing: '{manifest.runtime_directory}'.")

    return AssetVerificationReport(
        model_present=m_present,
        model_verified=m_ok,
        runtime_present=rt_present,
        runtime_verified=rt_verified,
        license_present=lic_ok,
        model_size_bytes=m_size,
        model_sha256=m_sha,
        executable_path=str(exe_path) if rt_present else None,
        executable_sha256=exe_sha,
        dll_files=tuple(dll_names),
        error_code=None if (m_ok and rt_verified) else err_code,
        issues=tuple(issues),
    )


def ensure_verified_assets_or_raise(
    *,
    project_root: Path,
    manifest: ModelManifest,
    receipt: LocalAssetReceipt | None = None,
    model_path_override: Path | None = None,
    runtime_dir_override: Path | None = None,
    executable_override: Path | None = None,
) -> AssetVerificationReport:
    report = verify_all_assets(
        project_root=project_root,
        manifest=manifest,
        receipt=receipt,
        model_path_override=model_path_override,
        runtime_dir_override=runtime_dir_override,
        executable_override=executable_override,
    )
    if not report.all_verified:
        raise LocalModelError(
            "; ".join(report.issues) or "Local AI model/runtime asset verification failed.",
            report.error_code or MODEL_ASSET_MISSING,
        )
    return report
