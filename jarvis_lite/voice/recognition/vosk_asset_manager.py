"""Optional Vosk small-model manifest inspection, planning, verification, and safe offline import."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import stat
import uuid
import zipfile
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from jarvis_lite.brain.local_model.integrity import compute_streaming_sha256
from jarvis_lite.config.schema import VoiceVoskConfig
from jarvis_lite.voice.recognition.errors import SttError
from jarvis_lite.voice.recognition.provider_policy import probe_vosk_dependency


@dataclass(frozen=True)
class VoskModelSpec:
    model_id: str
    provider_id: str
    language: str
    display_name: str
    archive_name: str
    download_url: str
    relative_directory: str
    approx_archive_bytes: int
    estimated_extracted_bytes: int
    estimated_ram_mb: int
    free_disk_reserve_mb: int
    published_sha256: str | None
    digest_provenance: str
    license: str
    multilingual_hinglish_supported: bool
    notes: str = ""


@dataclass(frozen=True)
class VoskPrepPlan:
    model_id: str
    provider_id: str
    language: str
    download_url: str
    archive_bytes_estimate: int
    extracted_bytes_estimate: int
    peak_temp_bytes_estimate: int
    free_disk_bytes: int
    required_free_bytes: int
    enough_disk_space: bool
    model_dir_exists: bool
    vosk_dependency_installed: bool
    vosk_dependency_note: str
    published_sha256: str | None
    digest_provenance: str
    requires_manual_digest_approval: bool
    license: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class VoskVerificationReport:
    verified: bool
    model_id: str
    provider_id: str
    model_dir: str
    assets_present: bool
    license_present: bool
    receipt_present: bool
    local_fingerprint: str | None
    published_sha256: str | None
    digest_provenance: str
    issues: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def load_vosk_manifest(manifest_path: Path) -> dict[str, VoskModelSpec]:
    if not manifest_path.is_file():
        raise SttError("STT_ASSETS_MISSING", f"Vosk manifest not found: {manifest_path}")
    raw = json.loads(manifest_path.read_text(encoding="utf-8"))
    models_raw = raw.get("models", {})
    out: dict[str, VoskModelSpec] = {}
    for mid, m in models_raw.items():
        out[mid] = VoskModelSpec(
            model_id=str(m["model_id"]),
            provider_id=str(m["provider_id"]),
            language=str(m["language"]),
            display_name=str(m["display_name"]),
            archive_name=str(m["archive_name"]),
            download_url=str(m["download_url"]),
            relative_directory=str(m["relative_directory"]),
            approx_archive_bytes=int(m["approx_archive_bytes"]),
            estimated_extracted_bytes=int(m["estimated_extracted_bytes"]),
            estimated_ram_mb=int(m["estimated_ram_mb"]),
            free_disk_reserve_mb=int(m["free_disk_reserve_mb"]),
            published_sha256=m.get("published_sha256"),
            digest_provenance=str(m.get("digest_provenance", "")),
            license=str(m.get("license", "Apache-2.0")),
            multilingual_hinglish_supported=bool(m.get("multilingual_hinglish_supported", False)),
            notes=str(m.get("notes", "")),
        )
    return out


def resolve_vosk_model_dir(config: VoiceVoskConfig, spec: VoskModelSpec, project_root: Path) -> Path:
    if config.model_path.strip():
        p = Path(config.model_path.strip())
        return p if p.is_absolute() else (project_root / p).resolve()
    return (project_root / spec.relative_directory).resolve()


def _resolve_manifest_spec(
    config: VoiceVoskConfig,
    project_root: Path,
    model_id: str | None = None,
) -> VoskModelSpec:
    mpath = Path(config.manifest_path)
    if not mpath.is_absolute():
        mpath = (project_root / mpath).resolve()
    specs = load_vosk_manifest(mpath)
    mid = (model_id or config.selected_model_id).strip()
    if mid not in specs:
        raise SttError("STT_ASSETS_MISSING", f"Unknown Vosk model ID '{mid}' in manifest.")
    return specs[mid]


def _check_directory_no_reparse(root: Path) -> list[str]:
    issues: list[str] = []
    try:
        st = os.lstat(root)
        if stat.S_ISLNK(st.st_mode):
            issues.append(f"Directory '{root}' is a symbolic link.")
    except OSError as exc:
        issues.append(f"Cannot lstat '{root}': {exc}")
        return issues

    for current, dirs, files in os.walk(root, followlinks=False):
        cp = Path(current)
        for name in list(dirs) + list(files):
            item = cp / name
            try:
                ist = os.lstat(item)
                if stat.S_ISLNK(ist.st_mode):
                    issues.append(f"Symbolic link rejected inside model directory: {item}")
                attrs = getattr(ist, "st_file_attributes", 0)
                if attrs & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x0400):
                    issues.append(f"Windows reparse point rejected inside model directory: {item}")
            except OSError as exc:
                issues.append(f"Stat failed for '{item}': {exc}")
    return issues


def _compute_directory_fingerprint(model_dir: Path) -> str:
    h = hashlib.sha256()
    entries: list[Path] = []
    for current, _dirs, files in os.walk(model_dir, followlinks=False):
        cp = Path(current)
        for fn in files:
            entries.append(cp / fn)
    for fp in sorted(entries, key=lambda p: p.relative_to(model_dir).as_posix()):
        rel = fp.relative_to(model_dir).as_posix()
        file_sha = compute_streaming_sha256(fp)
        h.update(f"{rel}:{file_sha}\n".encode("utf-8"))
    return h.hexdigest().lower()


def plan_vosk_model_preparation(
    *,
    config: VoiceVoskConfig,
    project_root: Path,
    model_id: str | None = None,
) -> VoskPrepPlan:
    spec = _resolve_manifest_spec(config, project_root, model_id=model_id)
    model_dir = resolve_vosk_model_dir(config, spec, project_root)
    disk = shutil.disk_usage(project_root)
    peak_temp = spec.approx_archive_bytes + spec.estimated_extracted_bytes
    required = peak_temp + spec.free_disk_reserve_mb * 1024 * 1024
    installed, _compat, dep_note = probe_vosk_dependency()
    return VoskPrepPlan(
        model_id=spec.model_id,
        provider_id=spec.provider_id,
        language=spec.language,
        download_url=spec.download_url,
        archive_bytes_estimate=spec.approx_archive_bytes,
        extracted_bytes_estimate=spec.estimated_extracted_bytes,
        peak_temp_bytes_estimate=peak_temp,
        free_disk_bytes=disk.free,
        required_free_bytes=required,
        enough_disk_space=disk.free >= required,
        model_dir_exists=model_dir.is_dir(),
        vosk_dependency_installed=installed,
        vosk_dependency_note=dep_note,
        published_sha256=spec.published_sha256,
        digest_provenance=spec.digest_provenance,
        requires_manual_digest_approval=spec.published_sha256 is None,
        license=spec.license,
    )


def verify_vosk_assets(
    *,
    config: VoiceVoskConfig,
    project_root: Path,
    model_id: str | None = None,
    deep_hash_verify: bool = False,
) -> VoskVerificationReport:
    """Strictly read-only verification of optional local Vosk model assets."""
    spec = _resolve_manifest_spec(config, project_root, model_id=model_id)
    model_dir = resolve_vosk_model_dir(config, spec, project_root)
    issues: list[str] = []

    if not model_dir.is_dir():
        return VoskVerificationReport(
            verified=False,
            model_id=spec.model_id,
            provider_id=spec.provider_id,
            model_dir=str(model_dir),
            assets_present=False,
            license_present=False,
            receipt_present=False,
            local_fingerprint=None,
            published_sha256=spec.published_sha256,
            digest_provenance=spec.digest_provenance,
            issues=[f"Vosk model directory not present at '{model_dir}'."],
        )

    issues.extend(_check_directory_no_reparse(model_dir))
    has_markers = any(
        (model_dir / rel).exists()
        for rel in ("conf/mfcc.conf", "am/final.mdl", "graph/HCLr.fst", "final.mdl")
    )
    if not has_markers:
        issues.append("Expected Vosk acoustic/graph files not found inside model directory.")

    license_present = any(
        (model_dir / name).is_file() for name in ("README", "LICENSE", "COPYING", "NOTICE")
    )

    receipt_path = Path(config.local_receipt_path)
    if not receipt_path.is_absolute():
        receipt_path = (project_root / receipt_path).resolve()
    receipt_present = receipt_path.is_file()
    recorded_fp: str | None = None
    if receipt_present:
        try:
            rdata = json.loads(receipt_path.read_text(encoding="utf-8"))
            recorded_fp = (rdata.get("models") or {}).get(spec.model_id, {}).get("local_fingerprint")
        except Exception as exc:  # noqa: BLE001
            issues.append(f"Corrupt Vosk local receipt JSON: {exc}")

    if config.require_asset_verification and not recorded_fp:
        issues.append("Vosk local approval receipt fingerprint missing; run explicit offline-import/verify.")

    local_fp: str | None = recorded_fp
    if deep_hash_verify and not issues:
        local_fp = _compute_directory_fingerprint(model_dir)
        if recorded_fp and local_fp != recorded_fp:
            issues.append("Vosk directory fingerprint mismatch against manifest.local.json.")

    return VoskVerificationReport(
        verified=len(issues) == 0,
        model_id=spec.model_id,
        provider_id=spec.provider_id,
        model_dir=str(model_dir),
        assets_present=has_markers,
        license_present=license_present,
        receipt_present=receipt_present,
        local_fingerprint=local_fp,
        published_sha256=spec.published_sha256,
        digest_provenance=spec.digest_provenance,
        issues=issues,
    )


def import_offline_vosk_model(
    *,
    config: VoiceVoskConfig,
    project_root: Path,
    source_path: Path,
    model_id: str | None = None,
    approve_unhashed: bool = False,
) -> VoskVerificationReport:
    """Safely extract/copy an explicitly provided Vosk zip or directory into models/stt/vosk/."""
    spec = _resolve_manifest_spec(config, project_root, model_id=model_id)
    if spec.published_sha256 is None and not approve_unhashed:
        raise SttError(
            "STT_DOWNLOAD_NOT_AUTHORIZED",
            (
                f"Vosk model '{spec.model_id}' does not publish an upstream SHA-256 digest "
                f"({spec.digest_provenance}). Re-run with explicit manual digest approval."
            ),
        )
    src = Path(source_path).resolve()
    if not src.exists():
        raise SttError("STT_ASSETS_MISSING", f"Offline Vosk source not found: {src}")

    dest_dir = resolve_vosk_model_dir(config, spec, project_root)
    dest_dir.parent.mkdir(parents=True, exist_ok=True)
    stage_dir = dest_dir.parent / f".stage_{uuid.uuid4().hex[:8]}"
    try:
        stage_dir.mkdir(parents=True, exist_ok=True)
        if src.is_dir():
            reparse_issues = _check_directory_no_reparse(src)
            if reparse_issues:
                raise SttError("STT_MODEL_HASH_MISMATCH", "; ".join(reparse_issues))
            shutil.copytree(src, stage_dir / "extracted", symlinks=False)
            content_root = stage_dir / "extracted"
        elif zipfile.is_zipfile(src):
            max_expanded = max(spec.estimated_extracted_bytes * 3, 250 * 1024 * 1024)
            total_uncompressed = 0
            extract_root = stage_dir / "ziproot"
            extract_root.mkdir(parents=True, exist_ok=True)
            with zipfile.ZipFile(src, "r") as zf:
                for info in zf.infolist():
                    mode = info.external_attr >> 16
                    if stat.S_ISLNK(mode):
                        raise SttError("STT_MODEL_HASH_MISMATCH", f"Zip symlink entry blocked: {info.filename}")
                    rel = Path(info.filename)
                    if rel.is_absolute() or ".." in rel.parts:
                        raise SttError("STT_MODEL_HASH_MISMATCH", f"Zip path traversal blocked: {info.filename}")
                    total_uncompressed += max(0, int(info.file_size))
                    if total_uncompressed > max_expanded:
                        raise SttError("STT_MODEL_HASH_MISMATCH", "Expanded Vosk archive size exceeds safe upper bound.")
                    target = (extract_root / rel).resolve()
                    if not target.is_relative_to(extract_root.resolve()):
                        raise SttError("STT_MODEL_HASH_MISMATCH", f"Archive escape blocked: {info.filename}")
                    if info.is_dir():
                        target.mkdir(parents=True, exist_ok=True)
                    else:
                        if target.exists():
                            raise SttError("STT_MODEL_HASH_MISMATCH", f"Archive collision detected: {info.filename}")
                        target.parent.mkdir(parents=True, exist_ok=True)
                        with zf.open(info, "r") as z_in, open(target, "wb") as f_out:
                            shutil.copyfileobj(z_in, f_out)
            children = [p for p in extract_root.iterdir()]
            content_root = children[0] if len(children) == 1 and children[0].is_dir() else extract_root
        else:
            raise SttError("STT_ASSETS_MISSING", f"Unsupported Vosk artifact format: {src}")

        if dest_dir.exists():
            shutil.rmtree(dest_dir)
        os.replace(content_root, dest_dir)
    finally:
        if stage_dir.exists():
            shutil.rmtree(stage_dir, ignore_errors=True)

    fp = _compute_directory_fingerprint(dest_dir)
    receipt_path = Path(config.local_receipt_path)
    if not receipt_path.is_absolute():
        receipt_path = (project_root / receipt_path).resolve()
    receipt_path.parent.mkdir(parents=True, exist_ok=True)
    existing: dict[str, Any] = {}
    if receipt_path.is_file():
        try:
            existing = json.loads(receipt_path.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            existing = {}
    models_sec = dict(existing.get("models", {}))
    models_sec[spec.model_id] = {
        "model_id": spec.model_id,
        "provider_id": spec.provider_id,
        "language": spec.language,
        "local_fingerprint": fp,
        "published_sha256": spec.published_sha256,
        "approved_without_upstream_sha256": approve_unhashed and spec.published_sha256 is None,
        "verified_at_utc": datetime.now(timezone.utc).isoformat(),
    }
    receipt_path.write_text(
        json.dumps({"schema_version": 1, "models": models_sec}, indent=2),
        encoding="utf-8",
    )
    return verify_vosk_assets(
        config=config,
        project_root=project_root,
        model_id=spec.model_id,
        deep_hash_verify=True,
    )
