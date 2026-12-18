"""Optional openWakeWord ONNX asset manifest verification, license audit, and safe offline import."""

from __future__ import annotations

import json
import os
import shutil
import stat
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from jarvis_lite.brain.local_model.integrity import compute_streaming_sha256
from jarvis_lite.config.schema import VoiceWakewordConfig
from jarvis_lite.voice.recognition.errors import SttError
from jarvis_lite.voice.wakeword.models import WakeAssetPrepPlan, WakeAssetVerificationReport
from jarvis_lite.voice.wakeword.openwakeword_backend import probe_openwakeword_dependencies


def load_wakeword_manifest(manifest_path: Path) -> dict[str, Any]:
    if not manifest_path.is_file():
        raise SttError("STT_ASSETS_MISSING", f"Wakeword manifest not found: {manifest_path}")
    return json.loads(manifest_path.read_text(encoding="utf-8"))


def _resolve_manifest(config: VoiceWakewordConfig, project_root: Path) -> dict[str, Any]:
    mpath = Path(config.manifest_path)
    if not mpath.is_absolute():
        mpath = (project_root / mpath).resolve()
    return load_wakeword_manifest(mpath)


def plan_wakeword_preparation(
    *,
    config: VoiceWakewordConfig,
    project_root: Path,
) -> WakeAssetPrepPlan:
    manifest = _resolve_manifest(config, project_root)
    assets = manifest.get("assets", {})
    total_bytes = 0
    missing: list[str] = []
    requires_manual = False
    for name, info in assets.items():
        total_bytes += int(info.get("approx_size_bytes", 0))
        if info.get("published_sha256") is None:
            requires_manual = True
        ap = (project_root / str(info["relative_path"])).resolve()
        if not ap.is_file():
            missing.append(str(name))
    reserve = int(manifest.get("free_disk_reserve_mb", 256)) * 1024 * 1024
    disk = shutil.disk_usage(project_root)
    installed, _compat, dep_note = probe_openwakeword_dependencies()
    return WakeAssetPrepPlan(
        provider=str(manifest.get("provider", "openwakeword")),
        target_phrase=str(manifest.get("target_phrase", "hey_jarvis")),
        total_download_bytes_estimate=total_bytes,
        total_extracted_bytes_estimate=total_bytes,
        free_disk_bytes=disk.free,
        required_free_bytes=total_bytes + reserve,
        enough_disk_space=disk.free >= (total_bytes + reserve),
        dependencies_installed=installed,
        dependency_note=dep_note,
        code_license=str(manifest.get("code_license", "Apache-2.0")),
        pretrained_model_license=str(manifest.get("pretrained_model_license", "CC BY-NC-SA 4.0")),
        non_commercial_notice=str(
            manifest.get(
                "non_commercial_pretrained_notice",
                "Pretrained openWakeWord models carry CC BY-NC-SA 4.0 (non-commercial) licensing.",
            )
        ),
        missing_files=tuple(missing),
        requires_manual_digest_approval=requires_manual,
    )


def verify_wakeword_assets(
    *,
    config: VoiceWakewordConfig,
    project_root: Path,
    deep_hash_verify: bool = False,
) -> WakeAssetVerificationReport:
    manifest = _resolve_manifest(config, project_root)
    assets = manifest.get("assets", {})
    missing: list[str] = []
    issues: list[str] = []
    hashes: dict[str, str] = {}

    for name, info in assets.items():
        ap = (project_root / str(info["relative_path"])).resolve()
        if not ap.is_relative_to(project_root.resolve()):
            issues.append(f"Unsafe asset path outside workspace: {info['relative_path']}")
            continue
        if not ap.is_file():
            missing.append(str(name))
            continue
        try:
            st = os.lstat(ap)
            if stat.S_ISLNK(st.st_mode):
                issues.append(f"Symlink asset rejected: {name}")
                continue
        except OSError as exc:
            issues.append(f"Stat error on '{name}': {exc}")
            continue
        if deep_hash_verify:
            hashes[str(name)] = compute_streaming_sha256(ap)
            exp = info.get("published_sha256")
            if exp and hashes[str(name)] != str(exp).lower():
                issues.append(f"SHA-256 mismatch for '{name}'.")

    receipt_path = Path(config.local_receipt_path)
    if not receipt_path.is_absolute():
        receipt_path = (project_root / receipt_path).resolve()
    receipt_present = receipt_path.is_file()
    if receipt_present and deep_hash_verify:
        try:
            rdata = json.loads(receipt_path.read_text(encoding="utf-8"))
            recorded = rdata.get("file_hashes") or {}
            for k, hval in hashes.items():
                if k in recorded and recorded[k] != hval:
                    issues.append(f"Local receipt hash mismatch for '{k}'.")
        except Exception as exc:  # noqa: BLE001
            issues.append(f"Corrupt wakeword local receipt JSON: {exc}")
    elif not receipt_present and not missing:
        issues.append("Local wakeword approval receipt missing (run prepare_wakeword --offline-import / --verify).")

    if missing:
        issues.append(f"Missing wake-word ONNX asset(s): {', '.join(missing)}")

    return WakeAssetVerificationReport(
        verified=len(issues) == 0 and len(missing) == 0,
        provider=str(manifest.get("provider", "openwakeword")),
        target_phrase=str(manifest.get("target_phrase", "hey_jarvis")),
        assets_present=len(missing) == 0,
        receipt_present=receipt_present,
        code_license=str(manifest.get("code_license", "Apache-2.0")),
        pretrained_model_license=str(manifest.get("pretrained_model_license", "CC BY-NC-SA 4.0")),
        file_hashes=hashes,
        missing_files=tuple(missing),
        issues=issues,
    )


def import_offline_wakeword_assets(
    *,
    config: VoiceWakewordConfig,
    project_root: Path,
    source_dir: Path,
    approve_noncommercial_and_unhashed: bool = False,
) -> WakeAssetVerificationReport:
    manifest = _resolve_manifest(config, project_root)
    if not approve_noncommercial_and_unhashed:
        raise SttError(
            "STT_DOWNLOAD_NOT_AUTHORIZED",
            "Importing openWakeWord pretrained ONNX assets requires explicit acknowledgment of CC BY-NC-SA 4.0 license and unhashed local digest verification.",
        )
    src_root = Path(source_dir).resolve()
    if not src_root.is_dir():
        raise SttError("STT_ASSETS_MISSING", f"Wakeword source directory not found: {src_root}")

    assets = manifest.get("assets", {})
    hashes: dict[str, str] = {}
    for name, info in assets.items():
        fn = str(info["filename"])
        src_file = src_root / fn
        if not src_file.is_file():
            raise SttError("STT_ASSETS_MISSING", f"Required wakeword ONNX file missing from source: {src_file}")
        st = os.lstat(src_file)
        if stat.S_ISLNK(st.st_mode):
            raise SttError("STT_UNSAFE_PATH", f"Symbolic link rejected in offline wakeword import: {fn}")
        dest = (project_root / str(info["relative_path"])).resolve()
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src_file, dest)
        hashes[str(name)] = compute_streaming_sha256(dest)

    receipt_path = Path(config.local_receipt_path)
    if not receipt_path.is_absolute():
        receipt_path = (project_root / receipt_path).resolve()
    receipt_path.parent.mkdir(parents=True, exist_ok=True)
    receipt_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "provider": manifest.get("provider", "openwakeword"),
                "target_phrase": manifest.get("target_phrase", "hey_jarvis"),
                "code_license": manifest.get("code_license", "Apache-2.0"),
                "pretrained_model_license": manifest.get("pretrained_model_license", "CC BY-NC-SA 4.0"),
                "noncommercial_acknowledged": True,
                "file_hashes": hashes,
                "verified_at_utc": datetime.now(timezone.utc).isoformat(),
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    return verify_wakeword_assets(config=config, project_root=project_root, deep_hash_verify=True)
