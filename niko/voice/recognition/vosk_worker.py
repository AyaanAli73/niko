"""Isolated project-local Python worker for optional Vosk KaldiRecognizer streaming."""

from __future__ import annotations

import base64
import json
import sys
from pathlib import Path
from typing import Any


def run_vosk_stream_transcribe(
    *,
    model_dir: Path,
    pcm_bytes: bytes,
    sample_rate: int = 16000,
    chunk_duration_ms: int = 160,
    recognizer_factory: Any = None,
) -> dict[str, Any]:
    """Process canonical 16kHz PCM16 audio strictly in bounded chunks via local Vosk model."""
    if not model_dir.is_dir():
        return {"ok": False, "error_code": "STT_ASSETS_MISSING", "message": f"Model dir missing: {model_dir}"}

    if recognizer_factory is None:
        try:
            import vosk  # type: ignore[import-not-found]
        except Exception as exc:  # noqa: BLE001
            return {
                "ok": False,
                "error_code": "STT_DEPENDENCY_MISSING",
                "message": f"Vosk runtime unavailable: {exc}",
            }
        vosk.SetLogLevel(-1)
        model = vosk.Model(str(model_dir))
        recognizer = vosk.KaldiRecognizer(model, float(sample_rate))
        recognizer.SetWords(True)
    else:
        recognizer = recognizer_factory(model_dir, sample_rate)

    bytes_per_ms = (sample_rate * 2) // 1000
    chunk_bytes = max(320, int(chunk_duration_ms) * bytes_per_ms)
    # align to 2-byte PCM16 sample boundary
    if chunk_bytes % 2:
        chunk_bytes += 1

    completed_texts: list[str] = []
    segments: list[dict[str, Any]] = []
    last_partial = ""

    for offset in range(0, len(pcm_bytes), chunk_bytes):
        chunk = pcm_bytes[offset : offset + chunk_bytes]
        if recognizer.AcceptWaveform(chunk):
            res_obj = json.loads(recognizer.Result() or "{}")
            txt = str(res_obj.get("text", "")).strip()
            if txt:
                completed_texts.append(txt)
                words = res_obj.get("result") or []
                if isinstance(words, list) and words:
                    start_ms = int(round(float(words[0].get("start", 0.0)) * 1000))
                    end_ms = int(round(float(words[-1].get("end", 0.0)) * 1000))
                    confs = [float(w["conf"]) for w in words if "conf" in w]
                    avg_conf = sum(confs) / len(confs) if confs else None
                    segments.append({"text": txt, "start_ms": start_ms, "end_ms": end_ms, "confidence": avg_conf})
                else:
                    segments.append({"text": txt, "start_ms": 0, "end_ms": 0, "confidence": None})
        else:
            part_obj = json.loads(recognizer.PartialResult() or "{}")
            pt = str(part_obj.get("partial", "")).strip()
            if pt:
                last_partial = pt

    final_obj = json.loads(recognizer.FinalResult() or "{}")
    final_txt = str(final_obj.get("text", "")).strip()
    if final_txt:
        completed_texts.append(final_txt)
        words = final_obj.get("result") or []
        if isinstance(words, list) and words:
            start_ms = int(round(float(words[0].get("start", 0.0)) * 1000))
            end_ms = int(round(float(words[-1].get("end", 0.0)) * 1000))
            confs = [float(w["conf"]) for w in words if "conf" in w]
            avg_conf = sum(confs) / len(confs) if confs else None
            segments.append({"text": final_txt, "start_ms": start_ms, "end_ms": end_ms, "confidence": avg_conf})
        else:
            segments.append({"text": final_txt, "start_ms": 0, "end_ms": 0, "confidence": None})

    merged = " ".join(part for part in completed_texts if part).strip()
    return {
        "ok": True,
        "text": merged,
        "partial_preview": last_partial,
        "segments": segments,
    }


def _main() -> int:
    raw = sys.stdin.read()
    if not raw.strip():
        sys.stdout.write(json.dumps({"ok": False, "error_code": "STT_PROCESSING_FAILED", "message": "Empty stdin IPC payload."}))
        return 2
    req = json.loads(raw)
    model_dir = Path(str(req["model_dir"])).resolve()
    pcm_bytes = base64.b64decode(str(req["pcm_b64"]).encode("ascii"))
    sample_rate = int(req.get("sample_rate", 16000))
    chunk_ms = int(req.get("chunk_duration_ms", 160))
    out = run_vosk_stream_transcribe(
        model_dir=model_dir,
        pcm_bytes=pcm_bytes,
        sample_rate=sample_rate,
        chunk_duration_ms=chunk_ms,
    )
    sys.stdout.write(json.dumps(out, ensure_ascii=False))
    return 0 if out.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(_main())
