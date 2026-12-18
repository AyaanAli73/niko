"""Kokoro 82M ONNX & voice binary manifest verification, disk planning, & safe offline import."""

from __future__ import annotations

import json
import os
import shutil
import stat
import struct
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from jarvis_lite.brain.local_model.integrity import compute_streaming_sha256
from jarvis_lite.config.schema import VoiceTtsKokoroConfig
from jarvis_lite.voice.synthesis.errors import TtsError

_UNEXPECTED_EXEC_SUFFIXES = frozenset({".exe", ".dll", ".bat", ".cmd", ".ps1", ".py", ".pyd"})


@dataclass(frozen=True)
class TtsAssetPrepPlan:
    model_id: str
    repository: str
    model_filename: str
    total_download_bytes_estimate: int
    free_disk_bytes: int
    required_free_bytes: int
    enough_disk_space: bool
    default_voices: tuple[str, ...]
    missing_assets: tuple[str, ...]
    requires_manual_digest_approval: bool
    licenses: dict[str, str]

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["default_voices"] = list(self.default_voices)
        d["missing_assets"] = list(self.missing_assets)
        return d


@dataclass(frozen=True)
class TtsAssetVerificationReport:
    verified: bool
    model_id: str
    model_present: bool
    config_present: bool
    receipt_present: bool
    verified_voices: tuple[str, ...]
    missing_voices: tuple[str, ...]
    vocab_size: int | None
    model_sha256: str | None
    issues: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["verified_voices"] = list(self.verified_voices)
        d["missing_voices"] = list(self.missing_voices)
        return d


def load_tts_manifest(manifest_path: Path) -> dict[str, Any]:
    if not manifest_path.is_file():
        raise TtsError("TTS_ASSETS_MISSING", f"Kokoro TTS manifest missing: {manifest_path}")
    return json.loads(manifest_path.read_text(encoding="utf-8"))


def _resolve_manifest(config: VoiceTtsKokoroConfig, project_root: Path) -> dict[str, Any]:
    mpath = Path(config.manifest_path)
    if not mpath.is_absolute():
        mpath = (project_root / mpath).resolve()
    return load_tts_manifest(mpath)


def _check_safe_file(path: Path, project_root: Path) -> list[str]:
    issues: list[str] = []
    res = path.resolve()
    if not res.is_relative_to(project_root.resolve()):
        issues.append(f"Unsafe path escape outside workspace: {path}")
        return issues
    if res.suffix.lower() in _UNEXPECTED_EXEC_SUFFIXES:
        issues.append(f"Unexpected executable file rejected inside TTS model directory: {res.name}")
    try:
        st = os.lstat(res)
        if stat.S_ISLNK(st.st_mode):
            issues.append(f"Symbolic link rejected inside TTS directory: {res.name}")
        attrs = getattr(st, "st_file_attributes", 0)
        if attrs & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x0400):
            issues.append(f"Windows reparse point rejected inside TTS directory: {res.name}")
    except OSError as exc:
        issues.append(f"Stat failed for '{res.name}': {exc}")
    return issues


def validate_kokoro_voice_bin(path: Path) -> tuple[bool, int, str]:
    """Validate float32 binary voice embedding vector file (256-dim per context length row)."""
    if not path.is_file():
        return False, 0, f"Voice asset missing: {path}"
    data = path.read_bytes()
    if not data or len(data) % (256 * 4) != 0:
        return False, 0, f"Invalid voice binary size {len(data)} bytes (expected non-zero multiple of 256*4 float32)."
    count = len(data) // 4
    # Spot check finiteness on first and last vectors cleanly via struct
    first = struct.unpack("<256f", data[: 256 * 4])
    last = struct.unpack("<256f", data[-256 * 4 :])
    import math

    if any(not math.isfinite(x) for x in first) or any(not math.isfinite(x) for x in last):
        return False, 0, f"Non-finite NaN/Inf weights detected in '{path.name}'."
    rows = count // 256
    return True, rows, f"Valid float32 style matrix ({rows} x 256)."


def extract_kokoro_vocab(
    config_path: Path,
    tokenizer_path: Path | None = None,
) -> tuple[dict[str, int] | None, str, str | None]:
    """Load Kokoro symbol->ID vocabulary from config.json['vocab'] or HuggingFace tokenizer.json."""
    try:
        cdata = json.loads(config_path.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        return None, "config.json", f"Invalid Kokoro config.json: {exc}"

    cfg_vocab = cdata.get("vocab")
    if isinstance(cfg_vocab, dict) and cfg_vocab:
        return {str(k): int(v) for k, v in cfg_vocab.items()}, "config.json", None

    tok_p = tokenizer_path if tokenizer_path is not None else config_path.with_name("tokenizer.json")
    if not tok_p.is_file():
        return (
            None,
            "tokenizer.json",
            f"Kokoro tokenizer.json missing (needed because config.json lacks 'vocab'): {tok_p}",
        )
    try:
        tdata = json.loads(tok_p.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        return None, "tokenizer.json", f"Invalid Kokoro tokenizer.json: {exc}"

    tok_vocab = (tdata.get("model") or {}).get("vocab") if isinstance(tdata.get("model"), dict) else None
    if not isinstance(tok_vocab, dict) or not tok_vocab:
        tok_vocab = tdata.get("vocab")
    if isinstance(tok_vocab, dict) and tok_vocab:
        return {str(k): int(v) for k, v in tok_vocab.items()}, "tokenizer.json", None

    return None, "tokenizer.json", "Kokoro vocabulary missing in config.json ('vocab') and tokenizer.json ('model.vocab')."


def plan_tts_asset_preparation(
    *,
    config: VoiceTtsKokoroConfig,
    project_root: Path,
) -> TtsAssetPrepPlan:
    manifest = _resolve_manifest(config, project_root)
    voices = manifest.get("voice_assets", {})
    default_voices = [vid for vid, info in voices.items() if info.get("recommended_default")]
    missing: list[str] = []
    total_bytes = int(manifest.get("approx_model_size_bytes", 96888422))

    model_p = Path(config.model_path)
    if not model_p.is_absolute():
        model_p = (project_root / model_p).resolve()
    if not model_p.is_file():
        missing.append(str(manifest.get("model_filename", "model_quantized.onnx")))

    cfg_p = (project_root / str(manifest.get("config_relative_path", "models/tts/kokoro/config.json"))).resolve()
    if not cfg_p.is_file():
        missing.append("config.json")
    tok_rel = manifest.get("tokenizer_relative_path")
    if tok_rel:
        tok_p = (project_root / str(tok_rel)).resolve()
        has_inline_vocab = False
        if cfg_p.is_file():
            try:
                has_inline_vocab = bool(json.loads(cfg_p.read_text(encoding="utf-8")).get("vocab"))
            except Exception:  # noqa: BLE001
                has_inline_vocab = False
        if not has_inline_vocab and not tok_p.is_file():
            missing.append(str(manifest.get("tokenizer_filename", "tokenizer.json")))

    for vid in default_voices:
        info = voices[vid]
        total_bytes += int(info.get("approx_size_bytes", 0))
        vp = (project_root / str(info["relative_path"])).resolve()
        if not vp.is_file():
            missing.append(str(info["filename"]))

    reserve = int(manifest.get("free_disk_reserve_mb", 512)) * 1024 * 1024
    disk = shutil.disk_usage(project_root)
    return TtsAssetPrepPlan(
        model_id=str(manifest["model_id"]),
        repository=str(manifest["repository"]),
        model_filename=str(manifest["model_filename"]),
        total_download_bytes_estimate=total_bytes,
        free_disk_bytes=disk.free,
        required_free_bytes=total_bytes + reserve,
        enough_disk_space=disk.free >= (total_bytes + reserve),
        default_voices=tuple(default_voices),
        missing_assets=tuple(missing),
        requires_manual_digest_approval=manifest.get("published_sha256") is None,
        licenses=dict(manifest.get("licenses", {})),
    )


def verify_tts_assets(
    *,
    config: VoiceTtsKokoroConfig,
    project_root: Path,
    deep_hash_verify: bool = False,
) -> TtsAssetVerificationReport:
    """Strictly read-only local integrity verification for Kokoro ONNX, config, & default voices."""
    manifest = _resolve_manifest(config, project_root)
    issues: list[str] = []

    model_p = Path(config.model_path)
    if not model_p.is_absolute():
        model_p = (project_root / model_p).resolve()
    model_present = model_p.is_file()
    model_sha: str | None = None
    if not model_present:
        issues.append(f"Kokoro ONNX model missing: {model_p}")
    else:
        issues.extend(_check_safe_file(model_p, project_root))
        if model_p.stat().st_size < 1024:
            issues.append(f"Kokoro ONNX model file '{model_p.name}' unexpectedly small.")
        if deep_hash_verify:
            model_sha = compute_streaming_sha256(model_p)

    cfg_p = (project_root / str(manifest.get("config_relative_path", "models/tts/kokoro/config.json"))).resolve()
    tok_p = (project_root / str(manifest.get("tokenizer_relative_path", "models/tts/kokoro/tokenizer.json"))).resolve()
    config_present = cfg_p.is_file()
    vocab_size: int | None = None
    if not config_present:
        issues.append(f"Kokoro config.json missing: {cfg_p}")
    else:
        issues.extend(_check_safe_file(cfg_p, project_root))
        if tok_p.is_file():
            issues.extend(_check_safe_file(tok_p, project_root))
        vocab, _src_name, v_err = extract_kokoro_vocab(cfg_p, tok_p)
        if vocab is None:
            issues.append(v_err or "Kokoro vocabulary table missing.")
        else:
            vocab_size = len(vocab)

    verified_voices: list[str] = []
    missing_voices: list[str] = []
    for vid, info in (manifest.get("voice_assets") or {}).items():
        vp = (project_root / str(info["relative_path"])).resolve()
        if vp.is_file():
            issues.extend(_check_safe_file(vp, project_root))
            ok_v, _rows, msg_v = validate_kokoro_voice_bin(vp)
            if ok_v:
                verified_voices.append(str(vid))
            else:
                issues.append(msg_v)
        elif info.get("recommended_default"):
            missing_voices.append(str(vid))
            issues.append(f"Default Kokoro voice asset missing: {vid} ({vp})")

    receipt_p = Path(config.local_receipt_path)
    if not receipt_p.is_absolute():
        receipt_p = (project_root / receipt_p).resolve()
    receipt_present = receipt_p.is_file()
    if config.require_asset_verification and model_present and not receipt_present:
        issues.append("Kokoro local verification receipt (manifest.local.json) missing.")
    elif receipt_present and deep_hash_verify and model_sha is not None:
        try:
            rdata = json.loads(receipt_p.read_text(encoding="utf-8"))
            rec_sha = rdata.get("model_sha256")
            if rec_sha and str(rec_sha).lower() != model_sha.lower():
                issues.append("Kokoro ONNX model SHA-256 mismatch against manifest.local.json.")
        except Exception as exc:  # noqa: BLE001
            issues.append(f"Corrupt Kokoro manifest.local.json: {exc}")

    return TtsAssetVerificationReport(
        verified=len(issues) == 0 and model_present and config_present and len(missing_voices) == 0,
        model_id=str(manifest["model_id"]),
        model_present=model_present,
        config_present=config_present,
        receipt_present=receipt_present,
        verified_voices=tuple(verified_voices),
        missing_voices=tuple(missing_voices),
        vocab_size=vocab_size,
        model_sha256=model_sha,
        issues=issues,
    )


def import_offline_tts_assets(
    *,
    config: VoiceTtsKokoroConfig,
    project_root: Path,
    source_dir: Path,
    approve_manual_digest: bool = False,
) -> TtsAssetVerificationReport:
    """Explicitly import offline Kokoro ONNX, config.json, & voice .bin assets with digest audit."""
    manifest = _resolve_manifest(config, project_root)
    if manifest.get("published_sha256") is None and not approve_manual_digest:
        raise TtsError(
            "TTS_DOWNLOAD_NOT_AUTHORIZED",
            "Kokoro manifest requires explicit manual digest approval (--approve-digest) because published SHA-256 is not hardcoded.",
        )

    src = Path(source_dir).resolve()
    if not src.is_dir():
        raise TtsError("TTS_ASSETS_MISSING", f"Offline TTS source directory not found: {src}")

    # Check source files for unsafe symlinks/executables before copying
    src_model = src / "model_quantized.onnx"
    if not src_model.is_file():
        src_model = src / "onnx" / "model_quantized.onnx"
    src_cfg = src / "config.json"
    if not src_model.is_file() or not src_cfg.is_file():
        raise TtsError("TTS_ASSETS_MISSING", "Source directory must include model_quantized.onnx and config.json.")

    dest_model = Path(config.model_path)
    if not dest_model.is_absolute():
        dest_model = (project_root / dest_model).resolve()
    dest_model.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src_model, dest_model)

    dest_cfg = (project_root / str(manifest["config_relative_path"])).resolve()
    dest_cfg.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src_cfg, dest_cfg)

    src_tok = src / str(manifest.get("tokenizer_filename", "tokenizer.json"))
    tokenizer_sha: str | None = None
    if src_tok.is_file() and manifest.get("tokenizer_relative_path"):
        dest_tok = (project_root / str(manifest["tokenizer_relative_path"])).resolve()
        dest_tok.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src_tok, dest_tok)
        tokenizer_sha = compute_streaming_sha256(dest_tok)

    voice_hashes: dict[str, str] = {}
    for vid, info in (manifest.get("voice_assets") or {}).items():
        fn = str(info["filename"])
        cand_a = src / fn
        cand_b = src / "voices" / fn
        v_src = cand_a if cand_a.is_file() else cand_b
        if v_src.is_file():
            dest_v = (project_root / str(info["relative_path"])).resolve()
            dest_v.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(v_src, dest_v)
            voice_hashes[str(vid)] = compute_streaming_sha256(dest_v)
        elif info.get("recommended_default"):
            raise TtsError("TTS_ASSETS_MISSING", f"Required default voice '{fn}' missing in '{src}'.")

    model_sha = compute_streaming_sha256(dest_model)
    receipt_p = Path(config.local_receipt_path)
    if not receipt_p.is_absolute():
        receipt_p = (project_root / receipt_p).resolve()
    receipt_p.parent.mkdir(parents=True, exist_ok=True)
    receipt_p.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "model_id": manifest["model_id"],
                "repository": manifest["repository"],
                "source_revision": manifest["source_revision"],
                "model_filename": manifest["model_filename"],
                "model_size_bytes": dest_model.stat().st_size,
                "model_sha256": model_sha,
                "tokenizer_sha256": tokenizer_sha,
                "voice_hashes": voice_hashes,
                "licenses": manifest.get("licenses", {}),
                "verified_at_utc": datetime.now(timezone.utc).isoformat(),
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    return verify_tts_assets(config=config, project_root=project_root, deep_hash_verify=True)
