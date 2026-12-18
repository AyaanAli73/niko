"""Strict UTF-8 whisper.cpp JSON output parser preserving verbatim raw text."""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from jarvis_lite.voice.recognition.errors import SttError
from jarvis_lite.voice.recognition.models import TranscriptSegment

MAX_WHISPER_JSON_BYTES = 2 * 1024 * 1024  # 2 MiB ceiling


@dataclass(frozen=True)
class ParsedWhisperJson:
    detected_language: str | None
    raw_text: str
    segments: tuple[TranscriptSegment, ...]
    native_json_bytes: int
    confidence_available: bool
    mean_no_speech_prob: float | None
    mean_logprob: float | None


def _finite_float(val: Any) -> float | None:
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        return None
    f = float(val)
    return f if math.isfinite(f) else None


def parse_whisper_json_output(
    json_path: Path,
    *,
    expected_dir: Path,
    launch_wall_time: float,
    utterance_offset_ms: int = 0,
) -> ParsedWhisperJson:
    """Validate ownership, recency, UTF-8 validity, and parse whisper.cpp JSON verbatim."""
    if not json_path.exists():
        raise SttError("STT_OUTPUT_INVALID", f"Expected whisper.cpp JSON output missing: {json_path.name}")
    if json_path.is_symlink():
        raise SttError("STT_UNSAFE_PATH", "Whisper JSON output is a symlink.")
    try:
        resolved = json_path.resolve()
        if not resolved.is_relative_to(expected_dir.resolve()):
            raise SttError("STT_UNSAFE_PATH", "Whisper JSON output path escaped temporary request workspace.")
    except OSError as exc:
        raise SttError("STT_OUTPUT_INVALID", f"Failed resolving output JSON path: {exc}") from exc

    st = json_path.stat()
    if st.st_size > MAX_WHISPER_JSON_BYTES or st.st_size == 0:
        raise SttError("STT_OUTPUT_INVALID", f"Whisper JSON output size {st.st_size} bytes is empty or oversized.")
    if st.st_mtime < (launch_wall_time - 2.0):
        raise SttError("STT_OUTPUT_STALE", "Whisper JSON output timestamp predates the current invocation.")

    try:
        raw_bytes = json_path.read_bytes()
        raw_str = raw_bytes.decode("utf-8", errors="strict")
    except (OSError, UnicodeDecodeError) as exc:
        raise SttError("STT_OUTPUT_INVALID", f"Invalid UTF-8 in whisper.cpp JSON output: {exc}") from exc

    try:
        payload = json.loads(raw_str)
    except json.JSONDecodeError as exc:
        raise SttError("STT_OUTPUT_INVALID", f"Malformed whisper.cpp JSON: {exc}") from exc

    if not isinstance(payload, dict):
        raise SttError("STT_OUTPUT_INVALID", "Whisper JSON root must be an object.")

    result_obj = payload.get("result") or {}
    det_lang = result_obj.get("language") if isinstance(result_obj, dict) else None
    if isinstance(det_lang, str):
        det_lang = det_lang.strip().lower() or None
    else:
        det_lang = None

    raw_segments = payload.get("transcription")
    if not isinstance(raw_segments, list):
        raise SttError("STT_OUTPUT_INVALID", "Whisper JSON missing 'transcription' segment array.")

    segments: list[TranscriptSegment] = []
    text_parts: list[str] = []
    no_speech_vals: list[float] = []
    logprob_vals: list[float] = []
    prev_end = 0

    for idx, item in enumerate(raw_segments):
        if not isinstance(item, dict):
            raise SttError("STT_OUTPUT_INVALID", f"Malformed segment object at index {idx}.")
        seg_text = item.get("text")
        if not isinstance(seg_text, str):
            raise SttError("STT_OUTPUT_INVALID", f"Segment {idx} missing text string.")

        offsets = item.get("offsets") or {}
        if isinstance(offsets, dict) and "from" in offsets and "to" in offsets:
            s_ms = int(offsets["from"])
            e_ms = int(offsets["to"])
        else:
            s_ms = prev_end
            e_ms = prev_end

        if s_ms < 0 or e_ms < s_ms:
            raise SttError("STT_OUTPUT_INVALID", f"Invalid segment timestamps [{s_ms}, {e_ms}] at index {idx}.")
        prev_end = e_ms

        nsp = _finite_float(item.get("no_speech_prob"))
        alp = _finite_float(item.get("avg_logprob"))
        if nsp is None and isinstance(item.get("tokens"), list) and item["tokens"]:
            # Compute token mean logprob only if genuine token probs exist
            tok_probs = [_finite_float(t.get("p")) for t in item["tokens"] if isinstance(t, dict)]
            valid_tp = [p for p in tok_probs if p is not None and p > 0.0]
            if valid_tp:
                alp = round(sum(math.log(p) for p in valid_tp) / len(valid_tp), 4)

        if nsp is not None:
            no_speech_vals.append(nsp)
        if alp is not None:
            logprob_vals.append(alp)

        segments.append(
            TranscriptSegment(
                segment_index=idx,
                start_ms=s_ms,
                end_ms=e_ms,
                capture_offset_start_ms=utterance_offset_ms + s_ms,
                capture_offset_end_ms=utterance_offset_ms + e_ms,
                text=seg_text,
                no_speech_prob=nsp,
                avg_logprob=alp,
            )
        )
        text_parts.append(seg_text)

    # Preserve verbatim segment concatenation trimmed only for outer whitespace
    combined_raw = "".join(text_parts).strip()
    mean_nsp = round(sum(no_speech_vals) / len(no_speech_vals), 4) if no_speech_vals else None
    mean_lp = round(sum(logprob_vals) / len(logprob_vals), 4) if logprob_vals else None
    conf_avail = bool(no_speech_vals or logprob_vals)

    return ParsedWhisperJson(
        detected_language=det_lang,
        raw_text=combined_raw,
        segments=tuple(segments),
        native_json_bytes=len(raw_bytes),
        confidence_available=conf_avail,
        mean_no_speech_prob=mean_nsp,
        mean_logprob=mean_lp,
    )
