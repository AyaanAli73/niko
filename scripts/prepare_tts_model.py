"""Plan, verify, download (explicitly authorized), or offline-import Kokoro 82M ONNX TTS assets."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import urllib.parse
import urllib.request
import uuid
from datetime import datetime, timezone
from pathlib import Path

from jarvis_lite.brain.local_model.integrity import compute_streaming_sha256
from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.config.paths import resolve_project_root
from jarvis_lite.voice.synthesis import (
    TtsError,
    import_offline_tts_assets,
    load_tts_manifest,
    plan_tts_asset_preparation,
    verify_tts_assets,
)

_APPROVED_HF_HOSTS = frozenset(
    {
        "huggingface.co",
        "cdn-lfs.huggingface.co",
        "cdn-lfs-us-1.huggingface.co",
        "cdn-lfs.hf.co",
        "cdn-lfs-us-1.hf.co",
        "cas-bridge.xethub.hf.co",
    }
)


def _download_file_verified(url: str, dest: Path) -> tuple[int, str]:
    parsed = urllib.parse.urlparse(url)
    host = (parsed.hostname or "").lower()
    if parsed.scheme != "https" or not (host in _APPROVED_HF_HOSTS or host.endswith((".huggingface.co", ".hf.co"))):
        raise TtsError("TTS_DOWNLOAD_NOT_AUTHORIZED", f"Blocked untrusted download host '{host}'.")

    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(f"{dest.name}.{uuid.uuid4().hex[:8]}.part")
    h = hashlib.sha256()
    nbytes = 0
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "JARVIS-Lite/0.1 (Offline TTS Asset Prep)"})
        with urllib.request.urlopen(req, timeout=120) as resp, tmp.open("wb") as out:
            while True:
                buf = resp.read(256 * 1024)
                if not buf:
                    break
                out.write(buf)
                h.update(buf)
                nbytes += len(buf)
        os.replace(tmp, dest)
        return nbytes, h.hexdigest().lower()
    except Exception as exc:  # noqa: BLE001
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass
        raise TtsError("TTS_SYNTHESIS_FAILED", f"Download failed for '{dest.name}': {exc}") from exc


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Prepare or verify Kokoro-82M ONNX Quantized & default EN/HI voices.")
    parser.add_argument("--plan", action="store_true", help="Inspect download plan, storage, & licenses (default).")
    parser.add_argument("--verify", action="store_true", help="Verify installed local Kokoro ONNX & voice assets.")
    parser.add_argument("--offline-import", default="", help="Local directory containing model_quantized.onnx, config.json, & voices.")
    parser.add_argument("--download", action="store_true", help="Explicitly download quantized ONNX + config + tokenizer + default voices (bm_george, hm_omega).")
    parser.add_argument("--approve-digest", action="store_true", help="Confirm local SHA-256 receipt when manifest omits upstream SHA.")
    parser.add_argument("--skip-existing", action="store_true", help="Reuse non-empty already-downloaded files and fetch only missing assets.")
    parser.add_argument("--json", action="store_true", help="Emit JSON output.")
    args = parser.parse_args(argv)

    root = resolve_project_root()
    kcfg = ConfigurationManager(project_root=root).load().config.voice.tts.kokoro

    if args.offline_import:
        rep = import_offline_tts_assets(
            config=kcfg,
            project_root=root,
            source_dir=Path(args.offline_import),
            approve_manual_digest=bool(args.approve_digest),
        )
        print(json.dumps(rep.to_dict(), indent=2) if args.json else f"Imported Kokoro assets verified={rep.verified}")
        return 0 if rep.verified else 1

    if args.download:
        if not args.approve_digest:
            raise TtsError(
                "TTS_DOWNLOAD_NOT_AUTHORIZED",
                "Explicit --approve-digest is required to authorize downloading ~93 MB Kokoro assets & recording SHA-256 receipt.",
            )
        mpath = (root / kcfg.manifest_path).resolve()
        manifest = load_tts_manifest(mpath)
        model_dest = (root / str(manifest["relative_path"])).resolve()
        cfg_dest = (root / str(manifest["config_relative_path"])).resolve()
        if args.skip_existing and model_dest.is_file() and model_dest.stat().st_size > 1024:
            nbytes = model_dest.stat().st_size
            model_sha = compute_streaming_sha256(model_dest)
        else:
            nbytes, model_sha = _download_file_verified(str(manifest["download_url"]), model_dest)
        if not (args.skip_existing and cfg_dest.is_file() and cfg_dest.stat().st_size > 0):
            _download_file_verified(str(manifest["config_download_url"]), cfg_dest)
        tokenizer_sha: str | None = None
        if manifest.get("tokenizer_download_url") and manifest.get("tokenizer_relative_path"):
            tok_dest = (root / str(manifest["tokenizer_relative_path"])).resolve()
            if args.skip_existing and tok_dest.is_file() and tok_dest.stat().st_size > 0:
                tokenizer_sha = compute_streaming_sha256(tok_dest)
            else:
                _tn, tokenizer_sha = _download_file_verified(str(manifest["tokenizer_download_url"]), tok_dest)
        v_hashes: dict[str, str] = {}
        for vid, vinfo in (manifest.get("voice_assets") or {}).items():
            if vinfo.get("recommended_default"):
                v_dest = (root / str(vinfo["relative_path"])).resolve()
                if args.skip_existing and v_dest.is_file() and v_dest.stat().st_size > 0:
                    vsha = compute_streaming_sha256(v_dest)
                else:
                    _vn, vsha = _download_file_verified(str(vinfo["download_url"]), v_dest)
                v_hashes[str(vid)] = vsha
        receipt_p = (root / kcfg.local_receipt_path).resolve()
        receipt_p.parent.mkdir(parents=True, exist_ok=True)
        receipt_p.write_text(
            json.dumps(
                {
                    "schema_version": 1,
                    "model_id": manifest["model_id"],
                    "repository": manifest["repository"],
                    "source_revision": manifest["source_revision"],
                    "model_filename": manifest["model_filename"],
                    "model_size_bytes": nbytes,
                    "model_sha256": model_sha,
                    "tokenizer_sha256": tokenizer_sha,
                    "voice_hashes": v_hashes,
                    "licenses": manifest.get("licenses", {}),
                    "verified_at_utc": datetime.now(timezone.utc).isoformat(),
                },
                indent=2,
            ),
            encoding="utf-8",
        )
        rep = verify_tts_assets(config=kcfg, project_root=root, deep_hash_verify=True)
        print(json.dumps(rep.to_dict(), indent=2) if args.json else f"Downloaded Kokoro assets verified={rep.verified}")
        return 0 if rep.verified else 1

    if args.verify:
        rep = verify_tts_assets(config=kcfg, project_root=root, deep_hash_verify=True)
        print(json.dumps(rep.to_dict(), indent=2) if args.json else f"Kokoro verified={rep.verified} | issues={rep.issues}")
        return 0 if rep.verified else 1

    plan = plan_tts_asset_preparation(config=kcfg, project_root=root)
    if args.json:
        print(json.dumps(plan.to_dict(), indent=2))
    else:
        print(f"Kokoro TTS Plan: {plan.model_id} ({plan.repository})")
        print(f"  Download Est : ~{plan.total_download_bytes_estimate // (1024 * 1024)} MB | Disk OK: {plan.enough_disk_space}")
        print(f"  Default Voices: {list(plan.default_voices)} | Missing: {list(plan.missing_assets)}")
        print(f"  Licenses     : {plan.licenses}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
