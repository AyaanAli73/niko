"""Tesseract executable discovery and tessdata asset verification (Part 8.3)."""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

from jarvis_lite.vision.visual.errors import VisualObservationError

ALLOWED_OCR_LANGUAGES = frozenset({"eng", "hin", "eng+hin", "hin+eng"})
DEFAULT_TESSERACT_CANDIDATES = (
    Path("runtimes/tesseract/tesseract.exe"),
    Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe"),
    Path(r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe"),
)


def validate_language_mode(language: str) -> str:
    """Validate requested OCR language mode against strict allowlist."""
    normalized = (language or "").strip().lower()
    if normalized not in ALLOWED_OCR_LANGUAGES:
        raise VisualObservationError(
            "OCR_LANGUAGE_MISSING",
            f"Unsupported OCR language mode '{language}'. Allowed: {sorted(ALLOWED_OCR_LANGUAGES)}.",
        )
    return normalized


def _project_root() -> Path:
    return Path(__file__).resolve().parents[3]


def _resolve_path(raw_path: str) -> Path:
    candidate = Path(raw_path)
    if candidate.is_absolute():
        return candidate
    return _project_root() / candidate


def resolve_tesseract_executable(config: Any) -> Path | None:
    """Discover local tesseract.exe without downloading or modifying system paths."""
    ocr_cfg = getattr(getattr(config, "screen", None), "ocr", None)
    configured = str(getattr(ocr_cfg, "executable_path", "") or "").strip()
    if configured:
        candidate = _resolve_path(configured)
        if candidate.is_file():
            return candidate
        return None

    for rel_or_abs in DEFAULT_TESSERACT_CANDIDATES:
        candidate = rel_or_abs if rel_or_abs.is_absolute() else (_project_root() / rel_or_abs)
        if candidate.is_file():
            return candidate

    which_hit = shutil.which("tesseract")
    if which_hit:
        hit_path = Path(which_hit)
        if hit_path.is_file():
            return hit_path
    return None


def resolve_tessdata_dir(config: Any) -> Path:
    """Resolve configured tessdata directory."""
    ocr_cfg = getattr(getattr(config, "screen", None), "ocr", None)
    raw = str(
        getattr(ocr_cfg, "tessdata_path", "")
        or getattr(ocr_cfg, "tessdata_dir", "models/ocr/tessdata")
        or "models/ocr/tessdata"
    )
    return _resolve_path(raw)


def _load_ocr_manifest() -> dict[str, Any]:
    root = _project_root()
    for rel in ("models/ocr/manifest.local.json", "models/ocr/manifest.example.json"):
        path = root / rel
        if path.is_file():
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    return data
            except Exception:
                return {}
    return {}


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while True:
            chunk = handle.read(65536)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def probe_tesseract_runtime(config: Any) -> dict[str, Any]:
    """Probe local tesseract.exe version without running OCR on any image."""
    exe = resolve_tesseract_executable(config)
    if exe is None:
        return {
            "available": False,
            "executable_path": "",
            "version": "",
            "error_code": "OCR_RUNTIME_MISSING",
            "error_message": "Tesseract OCR executable not found locally.",
        }
    try:
        proc = subprocess.run(
            [str(exe), "--version"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=5.0,
            shell=False,
            check=False,
        )
    except Exception as exc:
        return {
            "available": False,
            "executable_path": str(exe),
            "version": "",
            "error_code": "OCR_RUNTIME_MISSING",
            "error_message": f"Failed to execute Tesseract --version: {exc}",
        }

    if proc.returncode != 0:
        return {
            "available": False,
            "executable_path": str(exe),
            "version": "",
            "error_code": "OCR_RUNTIME_MISSING",
            "error_message": f"Tesseract --version exited with code {proc.returncode}.",
        }
    first_line = (proc.stdout or proc.stderr or "").splitlines()[0].strip() if (proc.stdout or proc.stderr) else ""
    return {
        "available": True,
        "executable_path": str(exe),
        "version": first_line,
        "error_code": None,
        "error_message": "",
    }


def verify_tessdata_assets(config: Any, language_mode: str = "eng+hin") -> dict[str, Any]:
    """Verify required traineddata files and optional manifest SHA-256 hashes."""
    normalized = validate_language_mode(language_mode)
    required_codes = [part for part in normalized.split("+") if part]
    tessdata_dir = resolve_tessdata_dir(config)
    manifest = _load_ocr_manifest()
    expected_hashes: dict[str, str] = {}
    for entry in manifest.get("tessdata", {}).get("languages", []):
        if isinstance(entry, dict) and entry.get("code") and entry.get("sha256"):
            expected_hashes[str(entry["code"]).lower()] = str(entry["sha256"]).lower()

    languages_info: dict[str, dict[str, Any]] = {}
    missing_languages: list[str] = []
    invalid_assets: list[str] = []

    for code in ("eng", "hin"):
        asset_path = tessdata_dir / f"{code}.traineddata"
        exists = asset_path.is_file()
        size_bytes = asset_path.stat().st_size if exists else 0
        expected_sha = expected_hashes.get(code, "")
        actual_sha = ""
        valid = False
        reason = ""
        if not exists:
            reason = "missing"
            if code in required_codes:
                missing_languages.append(code)
        elif size_bytes < 10_000:
            reason = "too_small"
            if code in required_codes:
                invalid_assets.append(code)
        elif expected_sha:
            actual_sha = _sha256_file(asset_path)
            if actual_sha != expected_sha:
                reason = "sha256_mismatch"
                if code in required_codes:
                    invalid_assets.append(code)
            else:
                valid = True
        else:
            valid = True

        languages_info[code] = {
            "path": str(asset_path),
            "present": exists,
            "valid": valid,
            "size_bytes": size_bytes,
            "sha256_verified": bool(expected_sha and valid),
            "reason": reason,
        }

    error_code: str | None = None
    if invalid_assets:
        error_code = "OCR_ASSET_INVALID"
    elif missing_languages:
        error_code = "OCR_LANGUAGE_MISSING"

    return {
        "available": error_code is None,
        "tessdata_dir": str(tessdata_dir),
        "requested_language": normalized,
        "languages": languages_info,
        "missing_languages": missing_languages,
        "invalid_assets": invalid_assets,
        "error_code": error_code,
    }
